package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Container;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.ChestType;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Universal, zero-hard-dependency, strictly server-safe storage &amp; digital terminal bridge for
 * {@link OalgoCompanionEntity} on Minecraft 26.4 / NeoForge 26.4 / Java 25.
 * <p>
 * Supported backends (zero compile-time imports of optional mods, zero {@code net.minecraft.client.*}):
 * <ol>
 *   <li>Double Chests ({@link ChestBlock#getContainer}) &amp; Vanilla {@link Container} (chests, barrels,
 *       shulker boxes, hoppers, droppers, furnaces) with double-chest half deduplication.</li>
 *   <li>NeoForge 26.4 {@link Capabilities.Item#BLOCK} ({@link ResourceHandler}&lt;{@link ItemResource}&gt;)
 *       probing {@code null, UP, NORTH, SOUTH, EAST, WEST, DOWN} (covers Sophisticated Storage/Controller,
 *       Functional Storage, Create Item Vaults, Iron Chests, Mekanism Bins, EnderIO, IE Crates).</li>
 *   <li>Applied Energistics 2 (AE2) ME Network via reflection, deduplicated by {@code IGrid} identity,
 *       with {@code IStorageService} inventory access and {@code ICraftingService} autocrafting.</li>
 *   <li>Refined Storage 2 (RS2) via reflection, deduplicated by {@code Network} identity, with
 *       {@code StorageNetworkComponent} and {@code AutocraftingNetworkComponent}.</li>
 *   <li>Simple Storage Network ({@code storagenetwork}) via reflection, deduplicated by master {@link BlockPos}.</li>
 *   <li>Storage Drawers reflection fallback when {@link Capabilities.Item#BLOCK} is absent.</li>
 * </ol>
 */
public final class CompanionStorageNetworkBridge {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    public static final int DEFAULT_RADIUS = 16;
    public static final int MIN_RADIUS = 1;
    public static final int MAX_RADIUS = 32;
    public static final int DEFAULT_MAX_CONTAINERS = 64;
    public static final int DEFAULT_MAX_ITEMS_PER_CONTAINER = 128;
    public static final int DEFAULT_SEARCH_LIMIT = 40;
    public static final int MAX_TRANSFER_COUNT = 2304;
    private static final int MAX_STOCK_MAP_CONTAINERS = 96;
    private static final int MAX_STOCK_MAP_ITEMS_PER_BACKEND = 512;
    private static final int MAX_Y_SPAN = 12;

    public static final String BACKEND_AE2 = "ae2";
    public static final String BACKEND_RS2 = "refined_storage";
    public static final String BACKEND_SSN = "simple_storage_network";
    public static final String BACKEND_DOUBLE_CHEST = "double_chest";
    public static final String BACKEND_VANILLA_CONTAINER = "vanilla_container";
    public static final String BACKEND_NEOFORGE_CAPABILITY = "neoforge_capability";
    public static final String BACKEND_STORAGE_DRAWERS = "storage_drawers";

    private static final Direction[] PROBE_DIRECTIONS = {
            null, Direction.UP, Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST, Direction.DOWN
    };

    private static final Map<String, List<String>> BILINGUAL_ALIASES = buildBilingualAliases();

    private CompanionStorageNetworkBridge() {
    }

    // =========================================================================
    // Pure-Java Public Records & Unit-Testable Helpers
    // =========================================================================

    /**
     * Pure-Java candidate descriptor for ranking storage backends during withdrawal or deposit.
     */
    public record StorageCandidate(
            int x,
            int y,
            int z,
            String backend,
            double distance,
            boolean isTerminal,
            boolean hasMatchingItem,
            boolean hasSpace,
            int availableCount
    ) {
        public BlockPos toBlockPos() {
            return new BlockPos(x, y, z);
        }
    }

    /**
     * Pure-Java input entry for {@link #planWithdrawAllocations}.
     */
    public record StorageSourceAmount(
            int x,
            int y,
            int z,
            String backend,
            int available
    ) {
    }

    /**
     * Pure-Java output allocation for {@link #planWithdrawAllocations}.
     */
    public record WithdrawAllocation(
            int x,
            int y,
            int z,
            String backend,
            int take
    ) {
    }

    /**
     * Normalizes an item ID to lowercase {@code namespace:path} (defaults to {@code minecraft:}).
     * Preserves {@code #tag} queries as lowercase.
     */
    public static String normalizeItemId(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim().toLowerCase(Locale.ROOT);
        if (trimmed.isEmpty()) {
            return "";
        }
        if (trimmed.startsWith("#")) {
            return trimmed;
        }
        if (!trimmed.contains(":")) {
            return "minecraft:" + trimmed;
        }
        return trimmed;
    }

    /**
     * Returns true if {@code backend} is a digital storage network terminal (AE2, RS2, SSN).
     */
    public static boolean isTerminalBackend(String backend) {
        if (backend == null) {
            return false;
        }
        return BACKEND_AE2.equals(backend)
                || BACKEND_RS2.equals(backend)
                || BACKEND_SSN.equals(backend);
    }

    /**
     * Computes a deterministic canonical key for a double-chest pair so both halves map to the
     * exact same key regardless of which half is scanned first.
     */
    public static long canonicalDoubleChestKey(BlockPos posA, BlockPos posB) {
        if (posA == null) {
            return posB == null ? 0L : posB.asLong();
        }
        if (posB == null) {
            return posA.asLong();
        }
        int cmp = compareBlockPos(posA, posB);
        return (cmp <= 0 ? posA : posB).asLong();
    }

    private static int compareBlockPos(BlockPos a, BlockPos b) {
        int c = Integer.compare(a.getX(), b.getX());
        if (c != 0) {
            return c;
        }
        c = Integer.compare(a.getY(), b.getY());
        if (c != 0) {
            return c;
        }
        return Integer.compare(a.getZ(), b.getZ());
    }

    /**
     * Convenience overload of {@link #matchesStorageQuery(String, String, Set, String)} without tags.
     */
    public static boolean matchesStorageQuery(String itemId, String displayName, String rawQuery) {
        return matchesStorageQuery(itemId, displayName, null, rawQuery);
    }

    /**
     * Pure-Java universal item query matcher supporting:
     * <ul>
     *   <li>Blank / {@code "*"} / {@code "all"} / {@code "tutto"} wildcards</li>
     *   <li>Exact registry ID ({@code minecraft:iron_ingot}), path-only ({@code iron_ingot}), and substring match</li>
     *   <li>Item tag queries ({@code #minecraft:planks}, {@code #c:ingots/iron}, {@code #logs})</li>
     *   <li>Italian &amp; English bilingual resource aliases ({@code ferro}, {@code legno}, {@code assi},
     *       {@code pietra}, {@code carbone}, {@code diamante}, {@code oro}, {@code rame}, {@code cibo}, etc.)</li>
     * </ul>
     */
    public static boolean matchesStorageQuery(
            String itemId,
            String displayName,
            Set<String> itemTags,
            String rawQuery
    ) {
        if (itemId == null || itemId.isBlank()) {
            return false;
        }
        if (rawQuery == null || rawQuery.isBlank()) {
            return true;
        }
        String q = rawQuery.trim().toLowerCase(Locale.ROOT);
        if (q.equals("*") || q.equals("all") || q.equals("tutto") || q.equals("everything")) {
            return true;
        }

        String full = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = full.indexOf(':');
        String path = colon >= 0 ? full.substring(colon + 1) : full;
        String name = displayName == null ? "" : displayName.trim().toLowerCase(Locale.ROOT);

        // #tag query
        if (q.startsWith("#")) {
            return matchesTagQuery(full, path, itemTags, q.substring(1));
        }

        // Exact ID or path match
        if (full.equals(q) || path.equals(q) || (!name.isEmpty() && name.equals(q))) {
            return true;
        }
        if (!q.contains(":") && full.equals("minecraft:" + q)) {
            return true;
        }

        // Check bilingual aliases (Italian / English common terms)
        List<String> aliasTargets = BILINGUAL_ALIASES.get(q);
        if (aliasTargets != null) {
            for (String target : aliasTargets) {
                if (target.startsWith("#")) {
                    if (matchesTagQuery(full, path, itemTags, target.substring(1))) {
                        return true;
                    }
                } else if (full.equals(target) || path.equals(target)
                        || full.contains(target) || path.contains(target)) {
                    return true;
                }
            }
        }

        // Multi-word space-separated tokens (e.g. "oak planks" -> matches "minecraft:oak_planks")
        if (q.contains(" ")) {
            String underscored = q.replace(' ', '_');
            if (full.equals(underscored) || path.equals(underscored)
                    || full.contains(underscored) || path.contains(underscored)) {
                return true;
            }
            String[] parts = q.split("\\s+");
            boolean allInFull = true;
            boolean allInName = !name.isEmpty();
            for (String part : parts) {
                if (part.isEmpty()) {
                    continue;
                }
                if (!full.contains(part)) {
                    allInFull = false;
                }
                if (allInName && !name.contains(part)) {
                    allInName = false;
                }
            }
            if (allInFull || allInName) {
                return true;
            }
        }

        // Fallback substring match on full ID, path, or display name
        return full.contains(q) || path.contains(q) || (!name.isEmpty() && name.contains(q));
    }

    private static boolean matchesTagQuery(String fullId, String path, Set<String> itemTags, String rawTag) {
        if (rawTag == null || rawTag.isBlank()) {
            return false;
        }
        String tag = rawTag.trim().toLowerCase(Locale.ROOT);
        if (tag.startsWith("#")) {
            tag = tag.substring(1);
        }
        if (itemTags != null && !itemTags.isEmpty()) {
            for (String t : itemTags) {
                if (t == null || t.isBlank()) {
                    continue;
                }
                String norm = t.trim().toLowerCase(Locale.ROOT);
                if (norm.startsWith("#")) {
                    norm = norm.substring(1);
                }
                if (norm.equals(tag) || (!tag.contains(":") && norm.endsWith(":" + tag))) {
                    return true;
                }
            }
        }
        // Heuristic fallback for common tags when itemTags set wasn't populated (e.g. pure-Java tests)
        if (tag.equals("minecraft:planks") || tag.equals("planks")) {
            return path.endsWith("_planks") || path.equals("planks");
        }
        if (tag.equals("minecraft:logs") || tag.equals("logs")) {
            return CompanionActionExecutor.isModdedLogId(fullId);
        }
        if (tag.equals("minecraft:coals") || tag.equals("coals")) {
            return path.equals("coal") || path.equals("charcoal");
        }
        if (tag.equals("minecraft:wool") || tag.equals("wool")) {
            return path.endsWith("_wool");
        }
        if (tag.equals("c:ingots") || tag.equals("forge:ingots") || tag.equals("ingots")) {
            return path.endsWith("_ingot");
        }
        if (tag.equals("c:ores") || tag.equals("minecraft:ores") || tag.equals("ores")) {
            return CompanionActionExecutor.isModdedOreId(fullId);
        }
        if (tag.equals("c:stones") || tag.equals("stones")) {
            return path.equals("stone") || path.equals("cobblestone") || path.equals("deepslate")
                    || path.equals("cobbled_deepslate") || path.equals("andesite")
                    || path.equals("diorite") || path.equals("granite");
        }
        return false;
    }

    /**
     * Pure-Java guard deciding whether the companion's offhand item should be deposited.
     * Keeps offhand shields/totems untouched when {@code filter} is blank or a wildcard
     * ({@code *}, {@code all}, {@code tutto}, {@code everything}); deposits offhand only when
     * an explicit non-wildcard filter matches the offhand item.
     */
    public static boolean shouldDepositOffhand(
            String filter,
            String offhandItemId,
            String offhandDisplayName,
            Set<String> offhandTags
    ) {
        if (filter == null || filter.isBlank() || offhandItemId == null || offhandItemId.isBlank()) {
            return false;
        }
        String q = filter.trim().toLowerCase(Locale.ROOT);
        if (q.equals("*") || q.equals("all") || q.equals("tutto") || q.equals("everything")) {
            return false;
        }
        return matchesStorageQuery(offhandItemId, offhandDisplayName, offhandTags, filter);
    }

    /**
     * Pure-Java greedy withdrawal planner across an ordered list of sources. Never allocates more
     * than {@code requestedCount} or more than each source's available count; skips zero/negative entries.
     */
    public static List<WithdrawAllocation> planWithdrawAllocations(
            List<StorageSourceAmount> sources,
            int requestedCount
    ) {
        if (sources == null || sources.isEmpty() || requestedCount <= 0) {
            return List.of();
        }
        int remaining = Math.min(requestedCount, MAX_TRANSFER_COUNT);
        List<WithdrawAllocation> plan = new ArrayList<>();
        for (StorageSourceAmount src : sources) {
            if (remaining <= 0) {
                break;
            }
            if (src == null || src.available() <= 0) {
                continue;
            }
            int take = Math.min(remaining, src.available());
            plan.add(new WithdrawAllocation(src.x(), src.y(), src.z(), src.backend(), take));
            remaining -= take;
        }
        return plan;
    }

    /**
     * Pure-Java deterministic storage backend ranker.
     * <ol>
     *   <li>Exact {@code preferredPosOpt} match first (if provided).</li>
     *   <li>When {@code preferTerminals}: AE2 &gt; RS2 &gt; SSN &gt; containers.</li>
     *   <li>When {@code preferMatchingStock}: containers already holding matching items before others.</li>
     *   <li>Containers with available space (for deposit) / higher available stock (for withdraw).</li>
     *   <li>Nearest distance, then deterministic coordinate tie-breaker.</li>
     * </ol>
     */
    public static List<StorageCandidate> rankStorageBackends(
            List<StorageCandidate> candidates,
            boolean preferTerminals,
            boolean preferMatchingStock,
            BlockPos preferredPosOpt
    ) {
        if (candidates == null || candidates.isEmpty()) {
            return List.of();
        }
        List<StorageCandidate> sorted = new ArrayList<>(candidates);
        sorted.sort((a, b) -> {
            if (preferredPosOpt != null) {
                boolean aPref = a.x() == preferredPosOpt.getX()
                        && a.y() == preferredPosOpt.getY()
                        && a.z() == preferredPosOpt.getZ();
                boolean bPref = b.x() == preferredPosOpt.getX()
                        && b.y() == preferredPosOpt.getY()
                        && b.z() == preferredPosOpt.getZ();
                if (aPref != bPref) {
                    return aPref ? -1 : 1;
                }
            }
            if (a.hasSpace() != b.hasSpace()) {
                return a.hasSpace() ? -1 : 1;
            }
            if (preferTerminals) {
                int aTier = backendPriorityTier(a.backend(), a.isTerminal());
                int bTier = backendPriorityTier(b.backend(), b.isTerminal());
                if (aTier != bTier) {
                    return Integer.compare(aTier, bTier);
                }
            }
            if (preferMatchingStock && a.hasMatchingItem() != b.hasMatchingItem()) {
                return a.hasMatchingItem() ? -1 : 1;
            }
            int distCmp = Double.compare(a.distance(), b.distance());
            if (distCmp != 0) {
                return distCmp;
            }
            int availCmp = Integer.compare(b.availableCount(), a.availableCount());
            if (availCmp != 0) {
                return availCmp;
            }
            int xCmp = Integer.compare(a.x(), b.x());
            if (xCmp != 0) {
                return xCmp;
            }
            int yCmp = Integer.compare(a.y(), b.y());
            if (yCmp != 0) {
                return yCmp;
            }
            return Integer.compare(a.z(), b.z());
        });
        return sorted;
    }

    private static int backendPriorityTier(String backend, boolean isTerminal) {
        if (BACKEND_AE2.equals(backend)) {
            return 0;
        }
        if (BACKEND_RS2.equals(backend)) {
            return 1;
        }
        if (BACKEND_SSN.equals(backend)) {
            return 2;
        }
        if (isTerminal) {
            return 3;
        }
        if (BACKEND_DOUBLE_CHEST.equals(backend) || BACKEND_NEOFORGE_CAPABILITY.equals(backend)) {
            return 4;
        }
        if (BACKEND_STORAGE_DRAWERS.equals(backend)) {
            return 5;
        }
        return 6;
    }

    private static Map<String, List<String>> buildBilingualAliases() {
        Map<String, List<String>> m = new HashMap<>();
        m.put("legno", List.of("#minecraft:logs", "#minecraft:planks", "log", "planks"));
        m.put("legna", List.of("#minecraft:logs", "log"));
        m.put("tronco", List.of("#minecraft:logs", "log"));
        m.put("tronchi", List.of("#minecraft:logs", "log"));
        m.put("wood", List.of("#minecraft:logs", "#minecraft:planks", "log", "planks"));
        m.put("logs", List.of("#minecraft:logs", "log"));
        m.put("assi", List.of("#minecraft:planks", "planks"));
        m.put("asse", List.of("#minecraft:planks", "planks"));
        m.put("planks", List.of("#minecraft:planks", "planks"));
        m.put("bastoni", List.of("minecraft:stick"));
        m.put("bastone", List.of("minecraft:stick"));
        m.put("bastoncini", List.of("minecraft:stick"));
        m.put("sticks", List.of("minecraft:stick"));
        m.put("pietra", List.of("minecraft:cobblestone", "minecraft:stone", "#c:stones"));
        m.put("ciottoli", List.of("minecraft:cobblestone", "minecraft:cobbled_deepslate"));
        m.put("cobble", List.of("minecraft:cobblestone", "minecraft:cobbled_deepslate"));
        m.put("ferro", List.of("minecraft:iron_ingot", "minecraft:raw_iron", "iron_ingot", "iron"));
        m.put("iron", List.of("minecraft:iron_ingot", "minecraft:raw_iron", "iron"));
        m.put("oro", List.of("minecraft:gold_ingot", "minecraft:raw_gold", "gold_ingot", "gold"));
        m.put("gold", List.of("minecraft:gold_ingot", "minecraft:raw_gold", "gold"));
        m.put("rame", List.of("minecraft:copper_ingot", "minecraft:raw_copper", "copper"));
        m.put("copper", List.of("minecraft:copper_ingot", "minecraft:raw_copper", "copper"));
        m.put("diamante", List.of("minecraft:diamond"));
        m.put("diamanti", List.of("minecraft:diamond"));
        m.put("diamonds", List.of("minecraft:diamond"));
        m.put("smeraldo", List.of("minecraft:emerald"));
        m.put("smeraldi", List.of("minecraft:emerald"));
        m.put("carbone", List.of("minecraft:coal", "minecraft:charcoal", "#minecraft:coals"));
        m.put("coal", List.of("minecraft:coal", "minecraft:charcoal", "#minecraft:coals"));
        m.put("torcia", List.of("minecraft:torch"));
        m.put("torce", List.of("minecraft:torch"));
        m.put("torches", List.of("minecraft:torch"));
        m.put("vetro", List.of("minecraft:glass", "glass"));
        m.put("sabbia", List.of("minecraft:sand", "sand"));
        m.put("terra", List.of("minecraft:dirt", "dirt"));
        m.put("ghiaia", List.of("minecraft:gravel", "gravel"));
        m.put("lana", List.of("#minecraft:wool", "_wool"));
        m.put("wool", List.of("#minecraft:wool", "_wool"));
        m.put("cibo", List.of("bread", "cooked_", "apple", "carrot", "potato", "steak", "porkchop", "chicken", "mutton"));
        m.put("food", List.of("bread", "cooked_", "apple", "carrot", "potato", "steak", "porkchop", "chicken", "mutton"));
        m.put("pane", List.of("minecraft:bread"));
        m.put("frecce", List.of("minecraft:arrow", "arrow"));
        m.put("freccia", List.of("minecraft:arrow", "arrow"));
        m.put("arrows", List.of("minecraft:arrow", "arrow"));
        m.put("pietrarossa", List.of("minecraft:redstone"));
        m.put("redstone", List.of("minecraft:redstone"));
        m.put("ossidiana", List.of("minecraft:obsidian"));
        m.put("lingotti", List.of("#c:ingots", "_ingot"));
        m.put("ingots", List.of("#c:ingots", "_ingot"));
        return Collections.unmodifiableMap(m);
    }

    // =========================================================================
    // Public Server-Side Storage & Terminal Bridge API
    // =========================================================================

    /**
     * Scans all nearby chests, double chests, capability containers, and digital storage terminals
     * (AE2, RS2, SSN) within {@code radius}, deduplicating double-chest halves and multi-block
     * digital networks.
     */
    public static JsonObject scanNearbyStorage(
            ServerLevel level,
            BlockPos center,
            int radius,
            String queryOpt,
            int maxContainers,
            int maxItemsPerContainer
    ) {
        if (level == null || center == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and center BlockPos are required");
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        int maxCont = clamp(maxContainers <= 0 ? DEFAULT_MAX_CONTAINERS : maxContainers, 1, 256);
        int maxItems = clamp(maxItemsPerContainer <= 0 ? DEFAULT_MAX_ITEMS_PER_CONTAINER : maxItemsPerContainer, 1, 512);
        String query = queryOpt == null ? "" : queryOpt.trim();

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, center, r);
        JsonArray containersArr = new JsonArray();
        JsonArray terminalsArr = new JsonArray();
        Map<String, Integer> totals = new LinkedHashMap<>();

        int containersIncluded = 0;
        for (DiscoveredEndpoint ep : endpoints) {
            if (!ep.isTerminal() && containersIncluded >= maxCont) {
                continue;
            }
            Map<String, StockEntry> stock = ep.adapter().listStock(query, maxItems);
            Set<String> craftables = ep.supportsAutocraft()
                    ? ep.adapter().getAutocraftableItems()
                    : Set.of();

            if (!query.isEmpty()) {
                // Include matching autocraftable-only items with count 0 for terminals
                for (String craftId : craftables) {
                    if (stock.size() >= maxItems) {
                        break;
                    }
                    if (!stock.containsKey(craftId) && matchesStorageQuery(craftId, "", null, query)) {
                        stock.put(craftId, new StockEntry(craftId, 0, true));
                    }
                }
                if (stock.isEmpty()) {
                    continue;
                }
            }

            long totalItems = 0;
            JsonArray itemsArr = new JsonArray();
            List<StockEntry> sortedEntries = new ArrayList<>(stock.values());
            sortedEntries.sort(Comparator.comparingInt(StockEntry::count).reversed()
                    .thenComparing(StockEntry::id));

            for (StockEntry entry : sortedEntries) {
                boolean autocraftable = entry.autocraftable() || craftables.contains(entry.id());
                totalItems += entry.count();
                if (entry.count() > 0) {
                    totals.merge(entry.id(), entry.count(), CompanionStorageNetworkBridge::safeAdd);
                }
                if (itemsArr.size() < maxItems) {
                    JsonObject io = new JsonObject();
                    io.addProperty("id", entry.id());
                    io.addProperty("count", entry.count());
                    io.addProperty("autocraftable", autocraftable);
                    itemsArr.add(io);
                }
            }

            JsonObject eo = new JsonObject();
            eo.addProperty("x", ep.pos().getX());
            eo.addProperty("y", ep.pos().getY());
            eo.addProperty("z", ep.pos().getZ());
            eo.addProperty("blockId", ep.blockId());
            eo.addProperty("backend", ep.backend());
            eo.addProperty("distance", round2(ep.distance()));
            eo.addProperty("supportsAutocraft", ep.supportsAutocraft());
            eo.addProperty("totalItems", totalItems);
            eo.addProperty("uniqueItems", sortedEntries.size());
            eo.add("items", itemsArr);

            if (ep.isTerminal()) {
                terminalsArr.add(eo);
            } else {
                containersArr.add(eo);
                containersIncluded++;
            }
        }

        JsonObject totalsObj = new JsonObject();
        List<Map.Entry<String, Integer>> sortedTotals = new ArrayList<>(totals.entrySet());
        sortedTotals.sort(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                .thenComparing(Map.Entry::getKey));
        for (Map.Entry<String, Integer> e : sortedTotals) {
            totalsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("radius", r);
        out.add("containers", containersArr);
        out.add("terminals", terminalsArr);
        out.add("totals", totalsObj);
        return out;
    }

    /**
     * Searches all nearby containers and deduplicated digital terminals for items matching {@code query}.
     */
    public static JsonObject searchStorage(
            ServerLevel level,
            BlockPos center,
            int radius,
            String query,
            int limit
    ) {
        if (level == null || center == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and center BlockPos are required");
        }
        String q = query == null ? "" : query.trim();
        if (q.isEmpty()) {
            return JsonUtil.err("MISSING_QUERY", "Parameter 'query' is required");
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        int cap = clamp(limit <= 0 ? DEFAULT_SEARCH_LIMIT : limit, 1, 200);

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, center, r);
        List<SearchMatch> matches = new ArrayList<>();
        long totalAvailable = 0L;
        boolean anyAutocraftable = false;

        for (DiscoveredEndpoint ep : endpoints) {
            Map<String, StockEntry> stock = ep.adapter().listStock(q, cap);
            Set<String> craftables = ep.supportsAutocraft()
                    ? ep.adapter().getAutocraftableItems()
                    : Set.of();

            for (StockEntry entry : stock.values()) {
                boolean autocraftable = entry.autocraftable() || craftables.contains(entry.id());
                if (autocraftable) {
                    anyAutocraftable = true;
                }
                totalAvailable += entry.count();
                matches.add(new SearchMatch(
                        entry.id(), entry.count(),
                        ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                        ep.backend(), ep.distance(), autocraftable
                ));
            }
            for (String craftId : craftables) {
                if (!stock.containsKey(craftId) && matchesStorageQuery(craftId, "", null, q)) {
                    anyAutocraftable = true;
                    matches.add(new SearchMatch(
                            craftId, 0,
                            ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                            ep.backend(), ep.distance(), true
                    ));
                }
            }
        }

        matches.sort(Comparator.comparingInt(SearchMatch::count).reversed()
                .thenComparingDouble(SearchMatch::distance)
                .thenComparing(SearchMatch::id));

        JsonArray arr = new JsonArray();
        for (int i = 0; i < Math.min(cap, matches.size()); i++) {
            SearchMatch m = matches.get(i);
            JsonObject mo = new JsonObject();
            mo.addProperty("id", m.id());
            mo.addProperty("count", m.count());
            mo.addProperty("x", m.x());
            mo.addProperty("y", m.y());
            mo.addProperty("z", m.z());
            mo.addProperty("backend", m.backend());
            mo.addProperty("distance", round2(m.distance()));
            mo.addProperty("autocraftable", m.autocraftable());
            arr.add(mo);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("query", q);
        out.addProperty("totalAvailable", totalAvailable);
        out.addProperty("autocraftable", anyAutocraftable);
        out.add("matches", arr);
        return out;
    }

    /**
     * Returns combined normalized item stock map across the companion's inventory plus all nearby
     * chests and deduplicated digital terminals within {@code radius}.
     */
    public static Map<String, Integer> getCombinedStockMap(OalgoCompanionEntity companion, int radius) {
        Map<String, Integer> stock = new LinkedHashMap<>();
        if (companion == null) {
            return stock;
        }
        // 1. Companion main inventory + offhand
        CompanionInventory inv = companion.getInventory();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty()) {
                String id = itemIdOf(st);
                if (!id.isEmpty()) {
                    stock.merge(id, st.getCount(), CompanionStorageNetworkBridge::safeAdd);
                }
            }
        }
        ItemStack off = inv.getOffHand();
        if (!off.isEmpty()) {
            String id = itemIdOf(off);
            if (!id.isEmpty()) {
                stock.merge(id, off.getCount(), CompanionStorageNetworkBridge::safeAdd);
            }
        }

        if (!(companion.level() instanceof ServerLevel level)) {
            return stock;
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        int counted = 0;
        for (DiscoveredEndpoint ep : endpoints) {
            if (!ep.isTerminal() && counted >= MAX_STOCK_MAP_CONTAINERS) {
                continue;
            }
            Map<String, StockEntry> epStock = ep.adapter().listStock("", MAX_STOCK_MAP_ITEMS_PER_BACKEND);
            for (StockEntry entry : epStock.values()) {
                if (entry.count() > 0) {
                    stock.merge(entry.id(), entry.count(), CompanionStorageNetworkBridge::safeAdd);
                }
            }
            if (!ep.isTerminal()) {
                counted++;
            }
        }
        return stock;
    }

    /**
     * Returns the set of normalized item IDs that nearby AE2 / RS2 networks can autocraft.
     */
    public static Set<String> getAutocraftableItems(ServerLevel level, BlockPos center, int radius) {
        Set<String> craftables = new LinkedHashSet<>();
        if (level == null || center == null) {
            return craftables;
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, center, r);
        for (DiscoveredEndpoint ep : endpoints) {
            if (ep.supportsAutocraft()) {
                craftables.addAll(ep.adapter().getAutocraftableItems());
            }
        }
        return craftables;
    }

    /**
     * Returns true if a nearby AE2, RS2, or SSN crafting terminal/grid is within {@code radius},
     * usable as a 3x3 crafting table equivalent.
     */
    public static boolean hasNearbyCraftingTerminal(ServerLevel level, BlockPos center, int radius) {
        if (level == null || center == null) {
            return false;
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int ySpan = Math.min(r, MAX_Y_SPAN);
        int minY = Math.max(level.getMinY(), cy - ySpan);
        int maxY = Math.min(level.getMaxY() - 1, cy + ySpan);
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dx = -r; dx <= r; dx++) {
            for (int dz = -r; dz <= r; dz++) {
                if (!level.isLoaded(cursor.set(cx + dx, cy, cz + dz))) {
                    continue;
                }
                for (int y = minY; y <= maxY; y++) {
                    cursor.set(cx + dx, y, cz + dz);
                    BlockState state = level.getBlockState(cursor);
                    if (state.isAir() || !state.hasBlockEntity()) {
                        continue;
                    }
                    Identifier bid = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                    String id = bid != null ? bid.toString().toLowerCase(Locale.ROOT) : "";
                    if (id.contains("crafting_grid") || id.contains("crafting_terminal")
                            || id.contains("storagenetwork:request")) {
                        return true;
                    }
                    BlockEntity be = level.getBlockEntity(cursor);
                    if (Ae2ReflectBackend.hasCraftingTerminalPart(be)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    /**
     * Withdraws up to {@code count} items matching {@code query} from ANY supported storage backend
     * at {@code pos} into {@code companion.getInventory()}.
     */
    public static JsonObject withdrawFromPos(OalgoCompanionEntity companion, BlockPos pos, String query, int count) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion, level, or pos");
        }
        if (!level.isLoaded(pos)) {
            return JsonUtil.err("CHUNK_UNLOADED", "Chunk not loaded at " + pos.toShortString());
        }
        int requested = clamp(count <= 0 ? 64 : count, 1, MAX_TRANSFER_COUNT);
        String filter = query == null ? "" : query.trim();
        StorageAdapter adapter = resolveAdapterAt(level, pos, null);
        if (adapter == null) {
            return JsonUtil.err("NO_STORAGE", "No supported storage or terminal at " + pos.toShortString());
        }

        Map<String, Integer> movedByItem = new LinkedHashMap<>();
        int moved = adapter.withdraw(companion.getInventory(), filter, requested, movedByItem);
        if (moved > 0) {
            companion.syncEquipmentFromInventory();
        }

        JsonObject itemsObj = new JsonObject();
        for (Map.Entry<String, Integer> e : movedByItem.entrySet()) {
            itemsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("ok", moved > 0);
        out.addProperty("moved", moved);
        out.addProperty("requested", requested);
        out.addProperty("remaining", Math.max(0, requested - moved));
        out.addProperty("query", filter);
        out.addProperty("backend", adapter.backendName());
        out.addProperty("x", pos.getX());
        out.addProperty("y", pos.getY());
        out.addProperty("z", pos.getZ());
        out.add("items", itemsObj);
        out.addProperty("message", moved > 0
                ? "Withdrew " + moved + " item(s) from " + adapter.backendName() + " at " + pos.toShortString()
                : "No matching items found or inventory full at " + pos.toShortString());
        return out;
    }

    /**
     * Deposits items matching {@code filter} (or all items if blank) from {@code companion.getInventory()}
     * into ANY supported storage backend at {@code pos}.
     */
    public static JsonObject depositToPos(OalgoCompanionEntity companion, BlockPos pos, String filter) {
        if (companion == null || pos == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion, level, or pos");
        }
        if (!level.isLoaded(pos)) {
            return JsonUtil.err("CHUNK_UNLOADED", "Chunk not loaded at " + pos.toShortString());
        }
        String query = filter == null ? "" : filter.trim();
        StorageAdapter adapter = resolveAdapterAt(level, pos, null);
        if (adapter == null) {
            return JsonUtil.err("NO_STORAGE", "No supported storage or terminal at " + pos.toShortString());
        }

        Map<String, Integer> movedByItem = new LinkedHashMap<>();
        int moved = adapter.deposit(companion.getInventory(), query, movedByItem);
        if (moved > 0) {
            companion.syncEquipmentFromInventory();
        }

        JsonObject itemsObj = new JsonObject();
        for (Map.Entry<String, Integer> e : movedByItem.entrySet()) {
            itemsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("ok", moved > 0);
        out.addProperty("moved", moved);
        out.addProperty("filter", query);
        out.addProperty("backend", adapter.backendName());
        out.addProperty("x", pos.getX());
        out.addProperty("y", pos.getY());
        out.addProperty("z", pos.getZ());
        out.add("items", itemsObj);
        out.addProperty("message", moved > 0
                ? "Deposited " + moved + " item(s) to " + adapter.backendName() + " at " + pos.toShortString()
                : "No matching items deposited at " + pos.toShortString());
        return out;
    }

    /**
     * Pulls up to {@code count} matching items across nearby terminals and chests into companion
     * inventory, honoring {@code preferredPosOpt} if provided.
     */
    public static JsonObject withdrawFromNearbyStorage(
            OalgoCompanionEntity companion,
            String query,
            int count,
            int radius,
            BlockPos preferredPosOpt
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        int requested = clamp(count <= 0 ? 64 : count, 1, MAX_TRANSFER_COUNT);
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        String filter = query == null ? "" : query.trim();

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        Map<BlockPos, DiscoveredEndpoint> byPos = new LinkedHashMap<>();
        List<StorageCandidate> candidates = new ArrayList<>();
        for (DiscoveredEndpoint ep : endpoints) {
            int avail = ep.adapter().countMatching(filter);
            if (avail <= 0) {
                continue;
            }
            byPos.put(ep.pos(), ep);
            candidates.add(new StorageCandidate(
                    ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                    ep.backend(), ep.distance(), ep.isTerminal(),
                    true, true, avail
            ));
        }

        List<StorageCandidate> ranked = rankStorageBackends(candidates, true, true, preferredPosOpt);
        List<StorageSourceAmount> planInputs = new ArrayList<>(ranked.size());
        for (StorageCandidate c : ranked) {
            planInputs.add(new StorageSourceAmount(c.x(), c.y(), c.z(), c.backend(), c.availableCount()));
        }
        List<WithdrawAllocation> allocations = planWithdrawAllocations(planInputs, requested);

        int totalMoved = 0;
        Map<String, Integer> movedByItem = new LinkedHashMap<>();
        JsonArray sourcesArr = new JsonArray();

        for (WithdrawAllocation alloc : allocations) {
            int remaining = requested - totalMoved;
            if (remaining <= 0) {
                break;
            }
            DiscoveredEndpoint ep = byPos.get(new BlockPos(alloc.x(), alloc.y(), alloc.z()));
            if (ep == null) {
                continue;
            }
            int want = Math.min(remaining, alloc.take());
            int moved = ep.adapter().withdraw(companion.getInventory(), filter, want, movedByItem);
            if (moved > 0) {
                totalMoved += moved;
                JsonObject so = new JsonObject();
                so.addProperty("x", alloc.x());
                so.addProperty("y", alloc.y());
                so.addProperty("z", alloc.z());
                so.addProperty("backend", alloc.backend());
                so.addProperty("moved", moved);
                sourcesArr.add(so);
            }
        }

        if (totalMoved > 0) {
            companion.syncEquipmentFromInventory();
        }

        JsonObject itemsObj = new JsonObject();
        for (Map.Entry<String, Integer> e : movedByItem.entrySet()) {
            itemsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("ok", totalMoved > 0);
        out.addProperty("moved", totalMoved);
        out.addProperty("requested", requested);
        out.addProperty("remaining", Math.max(0, requested - totalMoved));
        out.addProperty("query", filter);
        out.add("sources", sourcesArr);
        out.add("items", itemsObj);
        if (totalMoved == 0) {
            out.addProperty("message", "No matching items found in nearby storage (radius " + r + ")");
        }
        return out;
    }

    /**
     * Deposits matching items from companion inventory into nearby storage. Prefers
     * {@code preferredPosOpt}, then AE2/RS2/SSN digital terminals, then containers already holding
     * matching items, then the nearest container with space.
     */
    public static JsonObject depositToNearbyStorage(
            OalgoCompanionEntity companion,
            String filter,
            int radius,
            BlockPos preferredPosOpt
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        String query = filter == null ? "" : filter.trim();

        // Collect normalized IDs of items we plan to deposit so we can prefer chests that already hold them.
        Set<String> itemsToDeposit = new HashSet<>();
        CompanionInventory inv = companion.getInventory();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesStackQuery(st, query)) {
                String id = itemIdOf(st);
                if (!id.isEmpty()) {
                    itemsToDeposit.add(id);
                }
            }
        }
        ItemStack offhand = inv.getOffHand();
        if (shouldDepositOffhandStack(query, offhand)) {
            String id = itemIdOf(offhand);
            if (!id.isEmpty()) {
                itemsToDeposit.add(id);
            }
        }
        if (itemsToDeposit.isEmpty()) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("ok", false);
            out.addProperty("moved", 0);
            out.add("targets", new JsonArray());
            out.addProperty("message", "No matching items in companion inventory to deposit");
            return out;
        }

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        Map<BlockPos, DiscoveredEndpoint> byPos = new LinkedHashMap<>();
        List<StorageCandidate> candidates = new ArrayList<>();
        for (DiscoveredEndpoint ep : endpoints) {
            boolean hasSpace = ep.isTerminal() || ep.adapter().hasSpaceHint();
            if (!hasSpace) {
                continue;
            }
            boolean hasMatch = false;
            if (!ep.isTerminal()) {
                Map<String, StockEntry> stock = ep.adapter().listStock("", 64);
                for (String id : itemsToDeposit) {
                    if (stock.containsKey(id)) {
                        hasMatch = true;
                        break;
                    }
                }
            }
            byPos.put(ep.pos(), ep);
            candidates.add(new StorageCandidate(
                    ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                    ep.backend(), ep.distance(), ep.isTerminal(),
                    hasMatch, hasSpace, 0
            ));
        }

        List<StorageCandidate> ranked = rankStorageBackends(candidates, true, true, preferredPosOpt);
        int totalMoved = 0;
        JsonArray targetsArr = new JsonArray();
        Map<String, Integer> allMovedItems = new LinkedHashMap<>();

        for (StorageCandidate cand : ranked) {
            DiscoveredEndpoint ep = byPos.get(cand.toBlockPos());
            if (ep == null) {
                continue;
            }
            Map<String, Integer> movedHere = new LinkedHashMap<>();
            int moved = ep.adapter().deposit(inv, query, movedHere);
            if (moved > 0) {
                totalMoved += moved;
                for (Map.Entry<String, Integer> e : movedHere.entrySet()) {
                    allMovedItems.merge(e.getKey(), e.getValue(), CompanionStorageNetworkBridge::safeAdd);
                }
                JsonObject to = new JsonObject();
                to.addProperty("x", cand.x());
                to.addProperty("y", cand.y());
                to.addProperty("z", cand.z());
                to.addProperty("backend", cand.backend());
                to.addProperty("moved", moved);
                targetsArr.add(to);
            }
            if (!hasAnyMatchingInInventory(inv, query)) {
                break;
            }
        }

        if (totalMoved > 0) {
            companion.syncEquipmentFromInventory();
        }

        JsonObject itemsObj = new JsonObject();
        for (Map.Entry<String, Integer> e : allMovedItems.entrySet()) {
            itemsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("ok", totalMoved > 0);
        out.addProperty("moved", totalMoved);
        out.add("targets", targetsArr);
        out.add("items", itemsObj);
        if (totalMoved == 0) {
            out.addProperty("message", "No nearby storage accepted the items (radius " + r + ")");
        }
        return out;
    }

    /**
     * Submits a real autocrafting job to a nearby AE2 {@code ICraftingService} or RS2
     * {@code AutocraftingNetworkComponent}.
     */
    public static JsonObject requestTerminalAutocraft(
            OalgoCompanionEntity companion,
            String itemQuery,
            int count,
            int radius,
            BlockPos preferredPosOpt
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        String query = itemQuery == null ? "" : itemQuery.trim();
        if (query.isEmpty()) {
            return JsonUtil.err("MISSING_ITEM", "Parameter 'item' is required");
        }
        int requested = clamp(count <= 0 ? 1 : count, 1, MAX_TRANSFER_COUNT);
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        List<DiscoveredEndpoint> autocraftEndpoints = new ArrayList<>();
        for (DiscoveredEndpoint ep : endpoints) {
            if (ep.supportsAutocraft()) {
                autocraftEndpoints.add(ep);
            }
        }
        if (autocraftEndpoints.isEmpty()) {
            JsonObject out = JsonUtil.err("NO_AUTOCRAFT_TERMINAL",
                    "No AE2 or Refined Storage 2 autocrafting network found within radius " + r);
            out.addProperty("backend", "");
            out.addProperty("item", query);
            out.addProperty("count", requested);
            out.addProperty("status", "NO_TERMINAL");
            out.addProperty("message", out.get("error").getAsString());
            return out;
        }

        if (preferredPosOpt != null) {
            autocraftEndpoints.sort((a, b) -> {
                boolean ap = a.pos().equals(preferredPosOpt);
                boolean bp = b.pos().equals(preferredPosOpt);
                if (ap != bp) {
                    return ap ? -1 : 1;
                }
                return Double.compare(a.distance(), b.distance());
            });
        }

        JsonObject lastFailure = null;
        for (DiscoveredEndpoint ep : autocraftEndpoints) {
            AutocraftOutcome res = ep.adapter().requestAutocraft(level, query, requested);
            if (res.ok()) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("backend", ep.backend());
                out.addProperty("item", res.resolvedItemId());
                out.addProperty("count", requested);
                out.addProperty("status", res.status());
                out.addProperty("x", ep.pos().getX());
                out.addProperty("y", ep.pos().getY());
                out.addProperty("z", ep.pos().getZ());
                out.addProperty("message", res.message());
                return out;
            }
            if (!"NOT_CRAFTABLE".equals(res.status()) || lastFailure == null) {
                JsonObject fail = JsonUtil.err(res.status(), res.message());
                fail.addProperty("backend", ep.backend());
                fail.addProperty("item", res.resolvedItemId().isEmpty() ? query : res.resolvedItemId());
                fail.addProperty("count", requested);
                fail.addProperty("status", res.status());
                fail.addProperty("x", ep.pos().getX());
                fail.addProperty("y", ep.pos().getY());
                fail.addProperty("z", ep.pos().getZ());
                fail.addProperty("message", res.message());
                lastFailure = fail;
            }
        }
        return lastFailure != null ? lastFailure : JsonUtil.err("AUTOCRAFT_FAILED", "Autocraft request failed");
    }

    // =========================================================================
    // Spatial Discovery & Deduplication
    // =========================================================================

    private record StockEntry(String id, int count, boolean autocraftable) {
    }

    private record SearchMatch(
            String id, int count, int x, int y, int z,
            String backend, double distance, boolean autocraftable
    ) {
    }

    private record AutocraftOutcome(boolean ok, String resolvedItemId, String status, String message) {
    }

    private record DiscoveredEndpoint(
            BlockPos pos,
            String blockId,
            String backend,
            double distance,
            boolean isTerminal,
            boolean supportsAutocraft,
            StorageAdapter adapter
    ) {
    }

    private static final class DedupeContext {
        final Set<Long> visitedDoubleChests = new HashSet<>();
        final Set<Object> visitedAe2Grids = Collections.newSetFromMap(new IdentityHashMap<>());
        final Set<Object> visitedRs2Networks = Collections.newSetFromMap(new IdentityHashMap<>());
        final Set<BlockPos> visitedSsnMasters = new HashSet<>();
    }

    private static List<DiscoveredEndpoint> discoverNearbyEndpoints(
            ServerLevel level,
            BlockPos center,
            int radius
    ) {
        List<DiscoveredEndpoint> found = new ArrayList<>();
        DedupeContext dedupe = new DedupeContext();

        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int ySpan = Math.min(radius, MAX_Y_SPAN);
        int minY = Math.max(level.getMinY(), cy - ySpan);
        int maxY = Math.min(level.getMaxY() - 1, cy + ySpan);

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dx = -radius; dx <= radius; dx++) {
            int wx = cx + dx;
            for (int dz = -radius; dz <= radius; dz++) {
                int wz = cz + dz;
                if (!level.isLoaded(cursor.set(wx, cy, wz))) {
                    continue;
                }
                for (int y = minY; y <= maxY; y++) {
                    cursor.set(wx, y, wz);
                    BlockState state = level.getBlockState(cursor);
                    if (state.isAir() || !state.hasBlockEntity()) {
                        continue;
                    }
                    BlockPos immutable = cursor.immutable();
                    StorageAdapter adapter = resolveAdapterAt(level, immutable, dedupe);
                    if (adapter == null) {
                        continue;
                    }
                    Identifier bid = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                    String blockId = bid != null ? bid.toString() : "unknown";
                    double dist = Math.sqrt(immutable.distSqr(center));
                    found.add(new DiscoveredEndpoint(
                            immutable,
                            blockId,
                            adapter.backendName(),
                            dist,
                            isTerminalBackend(adapter.backendName()),
                            adapter.supportsAutocraft(),
                            adapter
                    ));
                }
            }
        }

        found.sort(Comparator.comparingInt((DiscoveredEndpoint e) -> backendPriorityTier(e.backend(), e.isTerminal()))
                .thenComparingDouble(DiscoveredEndpoint::distance));
        return found;
    }

    /**
     * Resolves the best {@link StorageAdapter} for the block at {@code pos}, optionally deduplicating
     * multi-block double chests and digital storage networks via {@code dedupe}.
     */
    private static StorageAdapter resolveAdapterAt(ServerLevel level, BlockPos pos, DedupeContext dedupe) {
        BlockState state = level.getBlockState(pos);
        if (state.isAir() || !state.hasBlockEntity()) {
            return null;
        }
        BlockEntity be = level.getBlockEntity(pos);
        if (be == null) {
            return null;
        }

        // 1. AE2 ME Network (reflection, deduplicated by IGrid identity)
        StorageAdapter ae2 = Ae2ReflectBackend.tryCreate(level, pos, be, dedupe);
        if (ae2 != null) {
            return ae2;
        }

        // 2. Refined Storage 2 Network (reflection, deduplicated by Network identity)
        StorageAdapter rs2 = Rs2ReflectBackend.tryCreate(level, pos, be, dedupe);
        if (rs2 != null) {
            return rs2;
        }

        // 3. Simple Storage Network (reflection, deduplicated by master BlockPos)
        StorageAdapter ssn = SsnReflectBackend.tryCreate(level, pos, be, dedupe);
        if (ssn != null) {
            return ssn;
        }

        // 4. Double Chest (ChestBlock.getContainer) with half deduplication
        if (state.getBlock() instanceof ChestBlock chestBlock) {
            ChestType chestType = state.hasProperty(ChestBlock.TYPE)
                    ? state.getValue(ChestBlock.TYPE)
                    : ChestType.SINGLE;
            if (chestType != ChestType.SINGLE) {
                Direction connected = ChestBlock.getConnectedDirection(state);
                BlockPos otherPos = pos.relative(connected);
                long pairKey = canonicalDoubleChestKey(pos, otherPos);
                if (dedupe != null && !dedupe.visitedDoubleChests.add(pairKey)) {
                    return null;
                }
                Container combined = ChestBlock.getContainer(chestBlock, state, level, pos, true);
                if (combined != null) {
                    return new VanillaContainerAdapter(combined, BACKEND_DOUBLE_CHEST);
                }
            }
        }

        // 5. Vanilla Container (single chests, barrels, shulkers, hoppers, droppers, furnaces)
        if (be instanceof Container container) {
            return new VanillaContainerAdapter(container, BACKEND_VANILLA_CONTAINER);
        }

        // 6. NeoForge 26.4 Capabilities.Item.BLOCK (ResourceHandler<ItemResource>)
        ResourceHandler<ItemResource> cap = probeItemCapability(level, pos);
        if (cap != null) {
            return new NeoForgeCapabilityAdapter(cap);
        }

        // 7. Storage Drawers reflection fallback when capability is absent
        return StorageDrawersReflectBackend.tryCreate(be);
    }

    private static ResourceHandler<ItemResource> probeItemCapability(ServerLevel level, BlockPos pos) {
        for (Direction dir : PROBE_DIRECTIONS) {
            try {
                ResourceHandler<ItemResource> handler = level.getCapability(Capabilities.Item.BLOCK, pos, dir);
                if (handler != null && handler.size() > 0) {
                    return handler;
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }

    // =========================================================================
    // StorageAdapter Interface + Vanilla & NeoForge Capability Backends
    // =========================================================================

    private interface StorageAdapter {
        String backendName();

        default boolean supportsAutocraft() {
            return false;
        }

        Map<String, StockEntry> listStock(String queryFilter, int maxUnique);

        int countMatching(String queryFilter);

        int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem);

        int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem);

        default boolean hasSpaceHint() {
            return true;
        }

        default Set<String> getAutocraftableItems() {
            return Set.of();
        }

        default AutocraftOutcome requestAutocraft(ServerLevel level, String itemQuery, int count) {
            return new AutocraftOutcome(false, "", "UNSUPPORTED", "Backend does not support autocrafting");
        }
    }

    private static final class VanillaContainerAdapter implements StorageAdapter {
        private final Container container;
        private final String backend;

        VanillaContainerAdapter(Container container, String backend) {
            this.container = container;
            this.backend = backend;
        }

        @Override
        public String backendName() {
            return backend;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            int size = container.getContainerSize();
            for (int i = 0; i < size; i++) {
                ItemStack st = container.getItem(i);
                if (st.isEmpty() || !matchesStackQuery(st, queryFilter)) {
                    continue;
                }
                String id = itemIdOf(st);
                if (id.isEmpty()) {
                    continue;
                }
                if (!counts.containsKey(id) && counts.size() >= maxUnique) {
                    continue;
                }
                counts.merge(id, st.getCount(), CompanionStorageNetworkBridge::safeAdd);
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            int size = container.getContainerSize();
            for (int i = 0; i < size; i++) {
                ItemStack st = container.getItem(i);
                if (!st.isEmpty() && matchesStackQuery(st, queryFilter)) {
                    total = safeAdd(total, st.getCount());
                }
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            int size = container.getContainerSize();
            for (int i = 0; i < size && remaining > 0; i++) {
                ItemStack stack = container.getItem(i);
                if (stack.isEmpty() || !matchesStackQuery(stack, queryFilter)) {
                    continue;
                }
                int want = Math.min(remaining, stack.getCount());
                ItemStack extracted = stack.copyWithCount(want);
                ItemStack leftover = inv.addItem(extracted);
                int accepted = want - leftover.getCount();
                if (accepted > 0) {
                    String id = itemIdOf(stack);
                    stack.shrink(accepted);
                    container.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                    moved += accepted;
                    remaining -= accepted;
                    if (!id.isEmpty()) {
                        movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                    }
                }
            }
            if (moved > 0) {
                container.setChanged();
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            int moved = depositMatchingSlots(inv, filter, movedByItem, stack -> {
                int before = stack.getCount();
                ItemStack leftover = insertIntoVanillaContainer(container, stack.copy());
                return before - leftover.getCount();
            });
            if (moved > 0) {
                container.setChanged();
            }
            return moved;
        }

        @Override
        public boolean hasSpaceHint() {
            int size = container.getContainerSize();
            for (int i = 0; i < size; i++) {
                ItemStack st = container.getItem(i);
                if (st.isEmpty() || st.getCount() < Math.min(st.getMaxStackSize(), container.getMaxStackSize())) {
                    return true;
                }
            }
            return false;
        }
    }

    private static final class NeoForgeCapabilityAdapter implements StorageAdapter {
        private final ResourceHandler<ItemResource> handler;

        NeoForgeCapabilityAdapter(ResourceHandler<ItemResource> handler) {
            this.handler = handler;
        }

        @Override
        public String backendName() {
            return BACKEND_NEOFORGE_CAPABILITY;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            int size = handler.size();
            for (int slot = 0; slot < size; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res == null || res.isEmpty()) {
                    continue;
                }
                int amt = handler.getAmountAsInt(slot);
                if (amt <= 0) {
                    continue;
                }
                ItemStack preview = res.toStack(1);
                if (!matchesStackQuery(preview, queryFilter)) {
                    continue;
                }
                String id = itemIdOf(preview);
                if (id.isEmpty()) {
                    continue;
                }
                if (!counts.containsKey(id) && counts.size() >= maxUnique) {
                    continue;
                }
                counts.merge(id, amt, CompanionStorageNetworkBridge::safeAdd);
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            int size = handler.size();
            for (int slot = 0; slot < size; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res == null || res.isEmpty()) {
                    continue;
                }
                int amt = handler.getAmountAsInt(slot);
                if (amt <= 0) {
                    continue;
                }
                if (matchesStackQuery(res.toStack(1), queryFilter)) {
                    total = safeAdd(total, amt);
                }
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            int size = handler.size();
            for (int slot = 0; slot < size && remaining > 0; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res == null || res.isEmpty()) {
                    continue;
                }
                int available = handler.getAmountAsInt(slot);
                if (available <= 0) {
                    continue;
                }
                ItemStack sample = res.toStack(1);
                if (!matchesStackQuery(sample, queryFilter)) {
                    continue;
                }
                String id = itemIdOf(sample);
                int maxPerPull = Math.min(remaining, available);
                int maxStack = Math.max(1, sample.getMaxStackSize());
                while (maxPerPull > 0 && remaining > 0) {
                    int chunk = Math.min(maxPerPull, maxStack);
                    int space = computeInventorySpaceFor(inv, sample, chunk);
                    if (space <= 0) {
                        return moved;
                    }
                    int want = Math.min(chunk, space);
                    int extracted = 0;
                    try (Transaction tx = Transaction.openRoot()) {
                        int got = handler.extract(slot, res, want, tx);
                        if (got > 0) {
                            ItemStack pulled = res.toStack(got);
                            ItemStack leftover = inv.addItem(pulled);
                            int accepted = got - leftover.getCount();
                            if (accepted == got) {
                                tx.commit();
                                extracted = got;
                            }
                        }
                    } catch (Throwable t) {
                        LOG.debug("[oalgomind] NeoForge capability extract failed: {}", t.toString());
                        break;
                    }
                    if (extracted <= 0) {
                        break;
                    }
                    moved += extracted;
                    remaining -= extracted;
                    maxPerPull -= extracted;
                    if (!id.isEmpty()) {
                        movedByItem.merge(id, extracted, CompanionStorageNetworkBridge::safeAdd);
                    }
                }
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, stack -> {
                ItemResource res = ItemResource.of(stack);
                try (Transaction tx = Transaction.openRoot()) {
                    int inserted = handler.insert(res, stack.getCount(), tx);
                    if (inserted > 0) {
                        tx.commit();
                    }
                    return inserted;
                } catch (Throwable t) {
                    LOG.debug("[oalgomind] NeoForge capability insert failed: {}", t.toString());
                    return 0;
                }
            });
        }

        @Override
        public boolean hasSpaceHint() {
            try {
                int size = handler.size();
                for (int slot = 0; slot < size; slot++) {
                    ItemResource res = handler.getResource(slot);
                    if (res == null || res.isEmpty()) {
                        return true;
                    }
                    long cap = handler.getCapacityAsLong(slot, res);
                    long amt = handler.getAmountAsLong(slot);
                    if (amt < cap) {
                        return true;
                    }
                }
                return false;
            } catch (Throwable ignored) {
                return true;
            }
        }
    }

    // =========================================================================
    // Reflection Backend 1: AE2 ME Network (Zero Hard Dependency)
    // =========================================================================

    private static final class Ae2ReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsInWorldGridNodeHost;
        private static Class<?> clsIPartHost;
        private static Class<?> clsIGridNode;
        private static Class<?> clsIGrid;
        private static Class<?> clsAEItemKey;
        private static Class<?> clsAEKeyFilter;
        private static Class<?> clsActionable;
        private static Class<?> clsIActionSource;
        private static Object aeKeyFilterNone;
        private static Object actionableModulate;
        private static Object actionableSimulate;
        private static Object emptyActionSource;
        private static Method mHostGetGridNode;
        private static Method mPartHostGetPart;
        private static Method mNodeGetGrid;
        private static Method mGridGetStorageService;
        private static Method mGridGetCraftingService;
        private static Method mStorageGetInventory;
        private static Method mMeStorageGetAvailableStacks;
        private static Method mMeStorageExtract;
        private static Method mMeStorageInsert;
        private static Method mAeItemKeyOfStack;
        private static Method mAeItemKeyToStack;
        private static Method mCraftingGetCraftables;
        private static Method mCraftingBeginCalc;
        private static Method mCraftingSubmitJob;

        private final Object grid;
        private final Object meStorage;
        private final Object craftingService;

        private Ae2ReflectBackend(Object grid, Object meStorage, Object craftingService) {
            this.grid = grid;
            this.meStorage = meStorage;
            this.craftingService = craftingService;
        }

        @SuppressWarnings({"unchecked", "rawtypes"})
        private static void ensureInit() {
            if (initialized) {
                return;
            }
            synchronized (Ae2ReflectBackend.class) {
                if (initialized) {
                    return;
                }
                try {
                    clsInWorldGridNodeHost = Class.forName("appeng.api.networking.IInWorldGridNodeHost");
                    clsIPartHost = tryLoadClass("appeng.api.parts.IPartHost");
                    clsIGridNode = Class.forName("appeng.api.networking.IGridNode");
                    clsIGrid = Class.forName("appeng.api.networking.IGrid");
                    clsAEItemKey = Class.forName("appeng.api.stacks.AEItemKey");
                    Class<?> clsAEKey = Class.forName("appeng.api.stacks.AEKey");
                    clsAEKeyFilter = tryLoadClass("appeng.api.storage.AEKeyFilter");
                    clsActionable = Class.forName("appeng.api.config.Actionable");
                    clsIActionSource = Class.forName("appeng.api.networking.security.IActionSource");
                    Class<?> clsStorageService = Class.forName("appeng.api.networking.storage.IStorageService");
                    Class<?> clsMeStorage = Class.forName("appeng.api.storage.MEStorage");
                    Class<?> clsCraftingService = Class.forName("appeng.api.networking.crafting.ICraftingService");

                    mHostGetGridNode = clsInWorldGridNodeHost.getMethod("getGridNode", Direction.class);
                    if (clsIPartHost != null) {
                        mPartHostGetPart = clsIPartHost.getMethod("getPart", Direction.class);
                    }
                    mNodeGetGrid = clsIGridNode.getMethod("getGrid");
                    mGridGetStorageService = clsIGrid.getMethod("getStorageService");
                    mGridGetCraftingService = clsIGrid.getMethod("getCraftingService");
                    mStorageGetInventory = clsStorageService.getMethod("getInventory");
                    mMeStorageGetAvailableStacks = clsMeStorage.getMethod("getAvailableStacks");
                    mMeStorageExtract = clsMeStorage.getMethod("extract", clsAEKey, long.class, clsActionable, clsIActionSource);
                    mMeStorageInsert = clsMeStorage.getMethod("insert", clsAEKey, long.class, clsActionable, clsIActionSource);
                    mAeItemKeyOfStack = clsAEItemKey.getMethod("of", ItemStack.class);
                    mAeItemKeyToStack = clsAEItemKey.getMethod("toStack", int.class);

                    actionableModulate = Enum.valueOf(clsActionable.asSubclass(Enum.class), "MODULATE");
                    actionableSimulate = Enum.valueOf(clsActionable.asSubclass(Enum.class), "SIMULATE");
                    emptyActionSource = clsIActionSource.getMethod("empty").invoke(null);

                    if (clsAEKeyFilter != null) {
                        aeKeyFilterNone = clsAEKeyFilter.getMethod("none").invoke(null);
                        mCraftingGetCraftables = clsCraftingService.getMethod("getCraftables", clsAEKeyFilter);
                    } else {
                        mCraftingGetCraftables = findMethodByName(clsCraftingService, "getCraftables", 0);
                    }
                    mCraftingBeginCalc = findMethodByName(clsCraftingService, "beginCraftingCalculation", 5);
                    if (mCraftingBeginCalc == null) {
                        mCraftingBeginCalc = findMethodByName(clsCraftingService, "beginCraftingCalculation", -1);
                    }
                    mCraftingSubmitJob = findMethodByName(clsCraftingService, "submitJob", 5);
                    if (mCraftingSubmitJob == null) {
                        mCraftingSubmitJob = findMethodByName(clsCraftingService, "submitJob", -1);
                    }

                    available = true;
                } catch (Throwable ignored) {
                    available = false;
                } finally {
                    initialized = true;
                }
            }
        }

        static boolean hasCraftingTerminalPart(BlockEntity be) {
            ensureInit();
            if (!available || be == null || clsIPartHost == null || mPartHostGetPart == null
                    || !clsIPartHost.isInstance(be)) {
                return false;
            }
            try {
                for (Direction d : Direction.values()) {
                    Object part = mPartHostGetPart.invoke(be, d);
                    if (part != null) {
                        String name = part.getClass().getSimpleName().toLowerCase(Locale.ROOT);
                        if (name.contains("craftingterminal")) {
                            return true;
                        }
                    }
                }
            } catch (Throwable ignored) {
            }
            return false;
        }

        static StorageAdapter tryCreate(ServerLevel level, BlockPos pos, BlockEntity be, DedupeContext dedupe) {
            ensureInit();
            if (!available || be == null) {
                return null;
            }
            try {
                Object grid = extractGrid(be);
                if (grid == null) {
                    return null;
                }
                if (dedupe != null && !dedupe.visitedAe2Grids.add(grid)) {
                    return null;
                }
                Object storageSvc = mGridGetStorageService.invoke(grid);
                if (storageSvc == null) {
                    return null;
                }
                Object meStorage = mStorageGetInventory.invoke(storageSvc);
                if (meStorage == null) {
                    return null;
                }
                Object craftingSvc = mGridGetCraftingService.invoke(grid);
                return new Ae2ReflectBackend(grid, meStorage, craftingSvc);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 reflection probe failed at {}: {}", pos, t.toString());
                return null;
            }
        }

        private static Object extractGrid(BlockEntity be) throws Exception {
            if (clsInWorldGridNodeHost.isInstance(be)) {
                for (Direction d : PROBE_DIRECTIONS) {
                    Object node = mHostGetGridNode.invoke(be, d);
                    if (node != null) {
                        Object g = mNodeGetGrid.invoke(node);
                        if (g != null) {
                            return g;
                        }
                    }
                }
            }
            // CableBusBlockEntity parts (CraftingTerminalPart, TerminalPart, etc.) via IPartHost
            if (clsIPartHost != null && mPartHostGetPart != null && clsIPartHost.isInstance(be)) {
                for (Direction d : PROBE_DIRECTIONS) {
                    Object part = mPartHostGetPart.invoke(be, d);
                    if (part != null) {
                        Object node = invokeZeroArg(part, "getGridNode");
                        if (node != null) {
                            Object g = mNodeGetGrid.invoke(node);
                            if (g != null) {
                                return g;
                            }
                        }
                    }
                }
            }
            // Fallback: IGridConnectedBlockEntity.getMainNode().getGrid()
            Method getMainNode = findMethodByName(be.getClass(), "getMainNode", 0);
            if (getMainNode != null) {
                Object managed = getMainNode.invoke(be);
                if (managed != null) {
                    Method getGrid = findMethodByName(managed.getClass(), "getGrid", 0);
                    if (getGrid != null) {
                        Object g = getGrid.invoke(managed);
                        if (g != null) {
                            return g;
                        }
                    }
                }
            }
            return null;
        }

        @Override
        public String backendName() {
            return BACKEND_AE2;
        }

        @Override
        public boolean supportsAutocraft() {
            return craftingService != null;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            try {
                Object keyCounter = mMeStorageGetAvailableStacks.invoke(meStorage);
                if (keyCounter instanceof Iterable<?> iterable) {
                    for (Object entry : iterable) {
                        Object key = invokeZeroArg(entry, "getKey");
                        if (!clsAEItemKey.isInstance(key)) {
                            continue;
                        }
                        long rawCount = toLong(invokeZeroArg(entry, "getLongValue"));
                        if (rawCount <= 0) {
                            continue;
                        }
                        ItemStack stack = (ItemStack) mAeItemKeyToStack.invoke(key, 1);
                        if (stack == null || stack.isEmpty() || !matchesStackQuery(stack, queryFilter)) {
                            continue;
                        }
                        String id = itemIdOf(stack);
                        if (id.isEmpty()) {
                            continue;
                        }
                        if (!counts.containsKey(id) && counts.size() >= maxUnique) {
                            continue;
                        }
                        int capped = (int) Math.min(Integer.MAX_VALUE, rawCount);
                        counts.merge(id, capped, CompanionStorageNetworkBridge::safeAdd);
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 listStock error: {}", t.toString());
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            for (StockEntry e : listStock(queryFilter, 256).values()) {
                total = safeAdd(total, e.count());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            try {
                Object keyCounter = mMeStorageGetAvailableStacks.invoke(meStorage);
                if (!(keyCounter instanceof Iterable<?> iterable)) {
                    return 0;
                }
                List<Object> matchingKeys = new ArrayList<>();
                for (Object entry : iterable) {
                    Object key = invokeZeroArg(entry, "getKey");
                    if (!clsAEItemKey.isInstance(key)) {
                        continue;
                    }
                    long avail = toLong(invokeZeroArg(entry, "getLongValue"));
                    if (avail <= 0) {
                        continue;
                    }
                    ItemStack sample = (ItemStack) mAeItemKeyToStack.invoke(key, 1);
                    if (sample != null && !sample.isEmpty() && matchesStackQuery(sample, queryFilter)) {
                        matchingKeys.add(key);
                    }
                }

                for (Object key : matchingKeys) {
                    if (remaining <= 0) {
                        break;
                    }
                    ItemStack sample = (ItemStack) mAeItemKeyToStack.invoke(key, 1);
                    String id = itemIdOf(sample);
                    int space = computeInventorySpaceFor(inv, sample, remaining);
                    if (space <= 0) {
                        break;
                    }
                    long sim = toLong(mMeStorageExtract.invoke(meStorage, key, (long) space, actionableSimulate, emptyActionSource));
                    if (sim <= 0) {
                        continue;
                    }
                    long extracted = toLong(mMeStorageExtract.invoke(meStorage, key, sim, actionableModulate, emptyActionSource));
                    if (extracted <= 0) {
                        continue;
                    }
                    int left = (int) extracted;
                    int maxStack = Math.max(1, sample.getMaxStackSize());
                    int acceptedTotal = 0;
                    while (left > 0) {
                        int chunk = Math.min(left, maxStack);
                        ItemStack stack = (ItemStack) mAeItemKeyToStack.invoke(key, chunk);
                        ItemStack leftover = inv.addItem(stack);
                        acceptedTotal += (chunk - leftover.getCount());
                        if (!leftover.isEmpty()) {
                            // Re-insert any unexpected leftover back into ME network
                            Object backKey = mAeItemKeyOfStack.invoke(null, leftover);
                            if (backKey != null) {
                                mMeStorageInsert.invoke(meStorage, backKey, (long) leftover.getCount(), actionableModulate, emptyActionSource);
                            }
                            break;
                        }
                        left -= chunk;
                    }
                    if (acceptedTotal > 0) {
                        moved += acceptedTotal;
                        remaining -= acceptedTotal;
                        if (!id.isEmpty()) {
                            movedByItem.merge(id, acceptedTotal, CompanionStorageNetworkBridge::safeAdd);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 withdraw error: {}", t.toString());
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, stack -> {
                try {
                    Object key = mAeItemKeyOfStack.invoke(null, stack);
                    if (key == null) {
                        return 0;
                    }
                    long inserted = toLong(mMeStorageInsert.invoke(meStorage, key, (long) stack.getCount(), actionableModulate, emptyActionSource));
                    return (int) Math.min(stack.getCount(), Math.max(0L, inserted));
                } catch (Throwable t) {
                    LOG.debug("[oalgomind] AE2 deposit error: {}", t.toString());
                    return 0;
                }
            });
        }

        @Override
        public Set<String> getAutocraftableItems() {
            Set<String> out = new LinkedHashSet<>();
            if (craftingService == null || mCraftingGetCraftables == null) {
                return out;
            }
            try {
                Object result = invokeGetCraftables();
                if (result instanceof Iterable<?> iterable) {
                    for (Object key : iterable) {
                        if (!clsAEItemKey.isInstance(key)) {
                            continue;
                        }
                        ItemStack stack = (ItemStack) mAeItemKeyToStack.invoke(key, 1);
                        String id = itemIdOf(stack);
                        if (!id.isEmpty()) {
                            out.add(id);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 getAutocraftableItems error: {}", t.toString());
            }
            return out;
        }

        private Object invokeGetCraftables() throws Exception {
            if (mCraftingGetCraftables.getParameterCount() == 1) {
                return mCraftingGetCraftables.invoke(craftingService, aeKeyFilterNone);
            }
            return mCraftingGetCraftables.invoke(craftingService);
        }

        @Override
        public AutocraftOutcome requestAutocraft(ServerLevel level, String itemQuery, int count) {
            if (craftingService == null || mCraftingBeginCalc == null || mCraftingSubmitJob == null) {
                return new AutocraftOutcome(false, "", "UNSUPPORTED", "AE2 ICraftingService methods unavailable");
            }
            try {
                Object targetKey = findMatchingCraftableKey(itemQuery);
                if (targetKey == null) {
                    return new AutocraftOutcome(false, itemQuery, "NOT_CRAFTABLE",
                            "No AE2 autocrafting pattern matches '" + itemQuery + "'");
                }
                ItemStack sample = (ItemStack) mAeItemKeyToStack.invoke(targetKey, 1);
                String resolvedId = itemIdOf(sample);

                // Resolve CalculationStrategy.REPORT_MISSING_ITEMS if present
                Object calcStrategy = null;
                Class<?>[] paramTypes = mCraftingBeginCalc.getParameterTypes();
                Object[] args = new Object[paramTypes.length];
                for (int i = 0; i < paramTypes.length; i++) {
                    Class<?> pt = paramTypes[i];
                    if (Level.class.isAssignableFrom(pt)) {
                        args[i] = level;
                    } else if (pt.getSimpleName().contains("CraftingSimulationRequester") || pt.isInterface() && pt.getName().contains("appeng.api.networking.crafting")) {
                        args[i] = java.lang.reflect.Proxy.newProxyInstance(
                                pt.getClassLoader(),
                                new Class<?>[]{pt},
                                (proxy, method, mArgs) -> {
                                    if ("getActionSource".equals(method.getName())) {
                                        return emptyActionSource;
                                    }
                                    return null;
                                }
                        );
                    } else if (pt.getName().equals("appeng.api.stacks.AEKey")) {
                        args[i] = targetKey;
                    } else if (pt == long.class || pt == Long.class) {
                        args[i] = (long) count;
                    } else if (pt.isEnum() && pt.getSimpleName().contains("CalculationStrategy")) {
                        calcStrategy = Enum.valueOf(pt.asSubclass(Enum.class), "REPORT_MISSING_ITEMS");
                        args[i] = calcStrategy;
                    }
                }

                Object futureObj = mCraftingBeginCalc.invoke(craftingService, args);
                if (!(futureObj instanceof Future<?> future)) {
                    return new AutocraftOutcome(false, resolvedId, "CALC_FAILED", "AE2 calculation did not return a Future");
                }
                Object plan = future.get(2500L, TimeUnit.MILLISECONDS);
                if (plan == null) {
                    return new AutocraftOutcome(false, resolvedId, "CALC_FAILED", "AE2 crafting plan was null");
                }
                Object simFlag = invokeZeroArg(plan, "simulation");
                if (Boolean.TRUE.equals(simFlag)) {
                    return new AutocraftOutcome(false, resolvedId, "MISSING_INGREDIENTS",
                            "AE2 network is missing ingredients to autocraft " + count + "x " + resolvedId);
                }

                Class<?>[] submitParams = mCraftingSubmitJob.getParameterTypes();
                Object[] submitArgs = new Object[submitParams.length];
                for (int i = 0; i < submitParams.length; i++) {
                    Class<?> pt = submitParams[i];
                    if (pt.isInstance(plan)) {
                        submitArgs[i] = plan;
                    } else if (pt.isInstance(emptyActionSource)) {
                        submitArgs[i] = emptyActionSource;
                    } else if (pt == boolean.class || pt == Boolean.class) {
                        submitArgs[i] = Boolean.FALSE;
                    } else {
                        submitArgs[i] = null;
                    }
                }
                Object submitRes = mCraftingSubmitJob.invoke(craftingService, submitArgs);
                Object successful = invokeZeroArg(submitRes, "successful");
                if (Boolean.TRUE.equals(successful)) {
                    return new AutocraftOutcome(true, resolvedId, "SUBMITTED",
                            "Submitted AE2 autocraft job for " + count + "x " + resolvedId);
                }
                Object errCode = invokeZeroArg(submitRes, "errorCode");
                String status = errCode != null ? errCode.toString() : "SUBMIT_FAILED";
                return new AutocraftOutcome(false, resolvedId, status,
                        "AE2 autocraft submission failed: " + status);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 requestAutocraft error: {}", t.toString());
                return new AutocraftOutcome(false, itemQuery, "ERROR", "AE2 autocraft error: " + t.getMessage());
            }
        }

        private Object findMatchingCraftableKey(String itemQuery) throws Exception {
            if (mCraftingGetCraftables == null) {
                return null;
            }
            Object result = invokeGetCraftables();
            if (result instanceof Iterable<?> iterable) {
                for (Object key : iterable) {
                    if (!clsAEItemKey.isInstance(key)) {
                        continue;
                    }
                    ItemStack stack = (ItemStack) mAeItemKeyToStack.invoke(key, 1);
                    if (stack != null && !stack.isEmpty() && matchesStackQuery(stack, itemQuery)) {
                        return key;
                    }
                }
            }
            return null;
        }
    }

    // =========================================================================
    // Reflection Backend 2: Refined Storage 2 (Zero Hard Dependency)
    // =========================================================================

    private static final class Rs2ReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsProvider;
        private static Class<?> clsNetwork;
        private static Class<?> clsStorageComp;
        private static Class<?> clsAutocraftComp;
        private static Class<?> clsRsItemResource;
        private static Class<?> clsAction;
        private static Class<?> clsActor;
        private static Class<?> clsCancellationToken;
        private static Object actionExecute;
        private static Object actionSimulate;
        private static Object actorEmpty;
        private static Object cancellationTokenNone;
        private static Method mProviderGetContainers;
        private static Method mNetworkGetComponent;
        private static Method mStorageGetAll;
        private static Method mStorageExtract;
        private static Method mStorageInsert;
        private static Method mRsItemOfStack;
        private static Method mRsItemToStackLong;
        private static Method mRsItemToStackZero;

        private final Object network;
        private final Object storageComp;
        private final Object autocraftComp;

        private Rs2ReflectBackend(Object network, Object storageComp, Object autocraftComp) {
            this.network = network;
            this.storageComp = storageComp;
            this.autocraftComp = autocraftComp;
        }

        @SuppressWarnings({"unchecked", "rawtypes"})
        private static void ensureInit() {
            if (initialized) {
                return;
            }
            synchronized (Rs2ReflectBackend.class) {
                if (initialized) {
                    return;
                }
                try {
                    clsProvider = Class.forName("com.refinedmods.refinedstorage.common.api.support.network.NetworkNodeContainerProvider");
                    clsNetwork = Class.forName("com.refinedmods.refinedstorage.api.network.Network");
                    clsStorageComp = Class.forName("com.refinedmods.refinedstorage.api.network.storage.StorageNetworkComponent");
                    clsAutocraftComp = tryLoadClass("com.refinedmods.refinedstorage.api.network.autocrafting.AutocraftingNetworkComponent");
                    clsRsItemResource = Class.forName("com.refinedmods.refinedstorage.common.support.resource.ItemResource");
                    Class<?> clsResourceKey = Class.forName("com.refinedmods.refinedstorage.api.resource.ResourceKey");
                    clsAction = Class.forName("com.refinedmods.refinedstorage.api.core.Action");
                    clsActor = Class.forName("com.refinedmods.refinedstorage.api.storage.Actor");
                    clsCancellationToken = tryLoadClass("com.refinedmods.refinedstorage.api.autocrafting.calculation.CancellationToken");

                    mProviderGetContainers = clsProvider.getMethod("getContainers");
                    mNetworkGetComponent = clsNetwork.getMethod("getComponent", Class.class);
                    mStorageGetAll = clsStorageComp.getMethod("getAll");
                    mStorageExtract = clsStorageComp.getMethod("extract", clsResourceKey, long.class, clsAction, clsActor);
                    mStorageInsert = clsStorageComp.getMethod("insert", clsResourceKey, long.class, clsAction, clsActor);
                    mRsItemOfStack = clsRsItemResource.getMethod("ofItemStack", ItemStack.class);
                    try {
                        mRsItemToStackLong = clsRsItemResource.getMethod("toItemStack", long.class);
                    } catch (NoSuchMethodException ignored) {
                        mRsItemToStackLong = null;
                    }
                    try {
                        mRsItemToStackZero = clsRsItemResource.getMethod("toItemStack");
                    } catch (NoSuchMethodException ignored) {
                        mRsItemToStackZero = null;
                    }

                    actionExecute = Enum.valueOf(clsAction.asSubclass(Enum.class), "EXECUTE");
                    actionSimulate = Enum.valueOf(clsAction.asSubclass(Enum.class), "SIMULATE");
                    Field fEmpty = clsActor.getField("EMPTY");
                    actorEmpty = fEmpty.get(null);
                    if (clsCancellationToken != null) {
                        try {
                            cancellationTokenNone = clsCancellationToken.getField("NONE").get(null);
                        } catch (Throwable ignored) {
                        }
                    }

                    available = true;
                } catch (Throwable ignored) {
                    available = false;
                } finally {
                    initialized = true;
                }
            }
        }

        static StorageAdapter tryCreate(ServerLevel level, BlockPos pos, BlockEntity be, DedupeContext dedupe) {
            ensureInit();
            if (!available || be == null) {
                return null;
            }
            try {
                Object network = extractNetwork(be);
                if (network == null) {
                    return null;
                }
                if (dedupe != null && !dedupe.visitedRs2Networks.add(network)) {
                    return null;
                }
                Object storageComp = mNetworkGetComponent.invoke(network, clsStorageComp);
                if (storageComp == null) {
                    return null;
                }
                Object autocraftComp = clsAutocraftComp != null
                        ? mNetworkGetComponent.invoke(network, clsAutocraftComp)
                        : null;
                return new Rs2ReflectBackend(network, storageComp, autocraftComp);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 reflection probe failed at {}: {}", pos, t.toString());
                return null;
            }
        }

        private static Object extractNetwork(BlockEntity be) throws Exception {
            // Fast path on AbstractBaseNetworkNodeContainerBlockEntity (Grid, Controller, DiskDrive)
            Object directNet = invokeZeroArg(be, "getNetworkForItem");
            if (directNet != null && clsNetwork.isInstance(directNet)) {
                return directNet;
            }
            Object provider = null;
            if (clsProvider.isInstance(be)) {
                provider = be;
            } else {
                Method getProvider = findMethodByName(be.getClass(), "getContainerProvider", 0);
                if (getProvider != null) {
                    provider = getProvider.invoke(be);
                }
            }
            if (provider == null) {
                return null;
            }
            Object containers = mProviderGetContainers.invoke(provider);
            if (containers instanceof Iterable<?> iterable) {
                for (Object container : iterable) {
                    Object node = invokeZeroArg(container, "getNode");
                    if (node != null) {
                        Object net = invokeZeroArg(node, "getNetwork");
                        if (net != null && clsNetwork.isInstance(net)) {
                            return net;
                        }
                    }
                }
            }
            return null;
        }

        private static ItemStack rsResourceToStack(Object resource, int count) throws Exception {
            if (mRsItemToStackLong != null) {
                ItemStack st = (ItemStack) mRsItemToStackLong.invoke(resource, (long) count);
                return st == null ? ItemStack.EMPTY : st;
            }
            if (mRsItemToStackZero != null) {
                ItemStack st = (ItemStack) mRsItemToStackZero.invoke(resource);
                return st == null ? ItemStack.EMPTY : st.copyWithCount(count);
            }
            return ItemStack.EMPTY;
        }

        @Override
        public String backendName() {
            return BACKEND_RS2;
        }

        @Override
        public boolean supportsAutocraft() {
            return autocraftComp != null;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            try {
                Object all = mStorageGetAll.invoke(storageComp);
                if (all instanceof Iterable<?> iterable) {
                    for (Object resAmount : iterable) {
                        Object resource = invokeZeroArg(resAmount, "resource");
                        if (!clsRsItemResource.isInstance(resource)) {
                            continue;
                        }
                        long amt = toLong(invokeZeroArg(resAmount, "amount"));
                        if (amt <= 0) {
                            continue;
                        }
                        ItemStack sample = rsResourceToStack(resource, 1);
                        if (sample.isEmpty() || !matchesStackQuery(sample, queryFilter)) {
                            continue;
                        }
                        String id = itemIdOf(sample);
                        if (id.isEmpty()) {
                            continue;
                        }
                        if (!counts.containsKey(id) && counts.size() >= maxUnique) {
                            continue;
                        }
                        int capped = (int) Math.min(Integer.MAX_VALUE, amt);
                        counts.merge(id, capped, CompanionStorageNetworkBridge::safeAdd);
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 listStock error: {}", t.toString());
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            for (StockEntry e : listStock(queryFilter, 256).values()) {
                total = safeAdd(total, e.count());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            try {
                Object all = mStorageGetAll.invoke(storageComp);
                if (!(all instanceof Iterable<?> iterable)) {
                    return 0;
                }
                List<Object> matchingResources = new ArrayList<>();
                for (Object resAmount : iterable) {
                    Object resource = invokeZeroArg(resAmount, "resource");
                    if (!clsRsItemResource.isInstance(resource)) {
                        continue;
                    }
                    long amt = toLong(invokeZeroArg(resAmount, "amount"));
                    if (amt <= 0) {
                        continue;
                    }
                    ItemStack sample = rsResourceToStack(resource, 1);
                    if (!sample.isEmpty() && matchesStackQuery(sample, queryFilter)) {
                        matchingResources.add(resource);
                    }
                }
                for (Object resource : matchingResources) {
                    if (remaining <= 0) {
                        break;
                    }
                    ItemStack sample = rsResourceToStack(resource, 1);
                    String id = itemIdOf(sample);
                    int space = computeInventorySpaceFor(inv, sample, remaining);
                    if (space <= 0) {
                        break;
                    }
                    long sim = toLong(mStorageExtract.invoke(storageComp, resource, (long) space, actionSimulate, actorEmpty));
                    if (sim <= 0) {
                        continue;
                    }
                    long extracted = toLong(mStorageExtract.invoke(storageComp, resource, sim, actionExecute, actorEmpty));
                    if (extracted <= 0) {
                        continue;
                    }
                    int left = (int) extracted;
                    int maxStack = Math.max(1, sample.getMaxStackSize());
                    int acceptedTotal = 0;
                    while (left > 0) {
                        int chunk = Math.min(left, maxStack);
                        ItemStack stack = rsResourceToStack(resource, chunk);
                        ItemStack leftover = inv.addItem(stack);
                        acceptedTotal += (chunk - leftover.getCount());
                        if (!leftover.isEmpty()) {
                            Object backRes = mRsItemOfStack.invoke(null, leftover);
                            if (backRes != null) {
                                mStorageInsert.invoke(storageComp, backRes, (long) leftover.getCount(), actionExecute, actorEmpty);
                            }
                            break;
                        }
                        left -= chunk;
                    }
                    if (acceptedTotal > 0) {
                        moved += acceptedTotal;
                        remaining -= acceptedTotal;
                        if (!id.isEmpty()) {
                            movedByItem.merge(id, acceptedTotal, CompanionStorageNetworkBridge::safeAdd);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 withdraw error: {}", t.toString());
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, stack -> {
                try {
                    Object res = mRsItemOfStack.invoke(null, stack);
                    if (res == null) {
                        return 0;
                    }
                    long inserted = toLong(mStorageInsert.invoke(storageComp, res, (long) stack.getCount(), actionExecute, actorEmpty));
                    return (int) Math.min(stack.getCount(), Math.max(0L, inserted));
                } catch (Throwable t) {
                    LOG.debug("[oalgomind] RS2 deposit error: {}", t.toString());
                    return 0;
                }
            });
        }

        @Override
        public Set<String> getAutocraftableItems() {
            Set<String> out = new LinkedHashSet<>();
            if (autocraftComp == null) {
                return out;
            }
            try {
                Object outputs = invokeZeroArg(autocraftComp, "getOutputs");
                if (outputs instanceof Iterable<?> iterable) {
                    for (Object res : iterable) {
                        if (!clsRsItemResource.isInstance(res)) {
                            continue;
                        }
                        ItemStack sample = rsResourceToStack(res, 1);
                        String id = itemIdOf(sample);
                        if (!id.isEmpty()) {
                            out.add(id);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 getAutocraftableItems error: {}", t.toString());
            }
            return out;
        }

        @Override
        public AutocraftOutcome requestAutocraft(ServerLevel level, String itemQuery, int count) {
            if (autocraftComp == null) {
                return new AutocraftOutcome(false, "", "UNSUPPORTED", "RS2 AutocraftingNetworkComponent unavailable");
            }
            try {
                Object targetRes = null;
                String resolvedId = itemQuery;
                Object outputs = invokeZeroArg(autocraftComp, "getOutputs");
                if (outputs instanceof Iterable<?> iterable) {
                    for (Object res : iterable) {
                        if (!clsRsItemResource.isInstance(res)) {
                            continue;
                        }
                        ItemStack sample = rsResourceToStack(res, 1);
                        if (!sample.isEmpty() && matchesStackQuery(sample, itemQuery)) {
                            targetRes = res;
                            resolvedId = itemIdOf(sample);
                            break;
                        }
                    }
                }
                if (targetRes == null) {
                    return new AutocraftOutcome(false, itemQuery, "NOT_CRAFTABLE",
                            "No RS2 autocrafting pattern matches '" + itemQuery + "'");
                }

                Method startTask = findMethodByName(autocraftComp.getClass(), "startTask", 5);
                if (startTask == null) {
                    startTask = findMethodByName(autocraftComp.getClass(), "startTask", -1);
                }
                if (startTask != null) {
                    Class<?>[] pts = startTask.getParameterTypes();
                    Object[] args = new Object[pts.length];
                    for (int i = 0; i < pts.length; i++) {
                        Class<?> pt = pts[i];
                        if (pt.isInstance(targetRes)) {
                            args[i] = targetRes;
                        } else if (pt == long.class || pt == Long.class) {
                            args[i] = (long) count;
                        } else if (pt.isInstance(actorEmpty)) {
                            args[i] = actorEmpty;
                        } else if (pt == boolean.class || pt == Boolean.class) {
                            args[i] = Boolean.FALSE;
                        } else if (clsCancellationToken != null && pt.isAssignableFrom(clsCancellationToken)) {
                            args[i] = cancellationTokenNone;
                        } else {
                            args[i] = null;
                        }
                    }
                    Object res = startTask.invoke(autocraftComp, args);
                    if (res instanceof CompletableFuture<?> cf) {
                        res = cf.get(2500L, TimeUnit.MILLISECONDS);
                    }
                    if (res instanceof Optional<?> opt) {
                        if (opt.isPresent()) {
                            return new AutocraftOutcome(true, resolvedId, "SUBMITTED",
                                    "Started RS2 autocraft task for " + count + "x " + resolvedId);
                        }
                        return new AutocraftOutcome(false, resolvedId, "MISSING_RESOURCES",
                                "RS2 could not start autocraft task for " + count + "x " + resolvedId);
                    }
                    if (res != null) {
                        String s = res.toString();
                        boolean ok = s.contains("STARTED") || s.contains("CREATED") || s.contains("SUCCESS")
                                || s.contains("ALREADY_RUNNING") || Boolean.TRUE.equals(res);
                        return new AutocraftOutcome(ok, resolvedId, ok ? "SUBMITTED" : s,
                                "RS2 autocraft result: " + s);
                    }
                }
                return new AutocraftOutcome(false, resolvedId, "UNSUPPORTED", "RS2 startTask method unavailable");
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 requestAutocraft error: {}", t.toString());
                return new AutocraftOutcome(false, itemQuery, "ERROR", "RS2 autocraft error: " + t.getMessage());
            }
        }
    }

    // =========================================================================
    // Reflection Backend 3: Simple Storage Network (Zero Hard Dependency)
    // =========================================================================

    private static final class SsnReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsTileMain;
        private static Class<?> clsTileConnectable;
        private static Class<?> clsItemStackMatcherDefault;

        private final Object masterTile;

        private SsnReflectBackend(Object masterTile) {
            this.masterTile = masterTile;
        }

        @SuppressWarnings({"unchecked", "rawtypes"})
        private static void ensureInit() {
            if (initialized) {
                return;
            }
            synchronized (SsnReflectBackend.class) {
                if (initialized) {
                    return;
                }
                clsTileMain = tryLoadClass("com.lothrazar.storagenetwork.block.main.TileMain");
                clsTileConnectable = tryLoadClass("com.lothrazar.storagenetwork.block.TileConnectable");
                clsItemStackMatcherDefault = tryLoadClass("com.lothrazar.storagenetwork.api.capabilities.ItemStackMatcherDefault");
                available = clsTileMain != null;
                initialized = true;
            }
        }

        static StorageAdapter tryCreate(ServerLevel level, BlockPos pos, BlockEntity be, DedupeContext dedupe) {
            ensureInit();
            if (!available || be == null) {
                return null;
            }
            try {
                Object master = null;
                BlockPos masterPos = null;
                if (clsTileMain.isInstance(be)) {
                    master = be;
                    masterPos = pos;
                } else if (clsTileConnectable != null && clsTileConnectable.isInstance(be)) {
                    Object dimPos = invokeZeroArg(be, "getMain");
                    if (dimPos != null) {
                        Object p = invokeZeroArg(dimPos, "getBlockPos");
                        if (p instanceof BlockPos bp) {
                            masterPos = bp;
                            BlockEntity mbe = level.isLoaded(bp) ? level.getBlockEntity(bp) : null;
                            if (mbe != null && clsTileMain.isInstance(mbe)) {
                                master = mbe;
                            }
                        }
                    }
                }
                if (master == null || masterPos == null) {
                    return null;
                }
                if (dedupe != null && !dedupe.visitedSsnMasters.add(masterPos)) {
                    return null;
                }
                return new SsnReflectBackend(master);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN reflection probe failed at {}: {}", pos, t.toString());
                return null;
            }
        }

        private Object fetchNetworkStacks() {
            Object netModule = invokeZeroArg(masterTile, "getNetwork");
            if (netModule != null) {
                Object stacks = invokeZeroArg(netModule, "getStacks");
                if (stacks != null) {
                    return stacks;
                }
            }
            return invokeZeroArg(masterTile, "getStacks");
        }

        @Override
        public String backendName() {
            return BACKEND_SSN;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            try {
                Object stacksObj = fetchNetworkStacks();
                if (stacksObj instanceof Iterable<?> iterable) {
                    for (Object o : iterable) {
                        if (!(o instanceof ItemStack st) || st.isEmpty() || !matchesStackQuery(st, queryFilter)) {
                            continue;
                        }
                        String id = itemIdOf(st);
                        if (id.isEmpty()) {
                            continue;
                        }
                        if (!counts.containsKey(id) && counts.size() >= maxUnique) {
                            continue;
                        }
                        counts.merge(id, st.getCount(), CompanionStorageNetworkBridge::safeAdd);
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN listStock error: {}", t.toString());
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            for (StockEntry e : listStock(queryFilter, 256).values()) {
                total = safeAdd(total, e.count());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            try {
                Object stacksObj = fetchNetworkStacks();
                Method requestMethod = findMethodByName(masterTile.getClass(), "request", 3);
                if (requestMethod == null) {
                    requestMethod = findMethodByName(masterTile.getClass(), "request", -1);
                }
                if (!(stacksObj instanceof Iterable<?> iterable) || requestMethod == null) {
                    return 0;
                }
                List<ItemStack> matching = new ArrayList<>();
                for (Object o : iterable) {
                    if (o instanceof ItemStack st && !st.isEmpty() && matchesStackQuery(st, queryFilter)) {
                        matching.add(st.copy());
                    }
                }
                for (ItemStack candidate : matching) {
                    if (remaining <= 0) {
                        break;
                    }
                    int want = Math.min(remaining, Math.min(candidate.getCount(), computeInventorySpaceFor(inv, candidate, remaining)));
                    if (want <= 0) {
                        continue;
                    }
                    Class<?>[] pts = requestMethod.getParameterTypes();
                    Object[] args = new Object[pts.length];
                    // MC 26.4 SSN: TileMain.request(ItemStackMatcherDefault, int size, boolean simulate)
                    Object matcher = tryBuildSsnMatcher(pts[0], candidate);
                    if (matcher == null) {
                        continue;
                    }
                    args[0] = matcher;
                    if (pts.length > 1) {
                        args[1] = want;
                    }
                    if (pts.length > 2) {
                        args[2] = Boolean.FALSE;
                    }
                    Object extractedObj = requestMethod.invoke(masterTile, args);
                    if (extractedObj instanceof ItemStack extracted && !extracted.isEmpty()) {
                        String id = itemIdOf(extracted);
                        int got = extracted.getCount();
                        ItemStack leftover = inv.addItem(extracted);
                        int accepted = got - leftover.getCount();
                        if (accepted > 0) {
                            moved += accepted;
                            remaining -= accepted;
                            if (!id.isEmpty()) {
                                movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                            }
                        }
                        if (!leftover.isEmpty()) {
                            Method insertMethod = findMethodByName(masterTile.getClass(), "insertStack", 2);
                            if (insertMethod != null) {
                                insertMethod.invoke(masterTile, leftover, Boolean.FALSE);
                            }
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN withdraw error: {}", t.toString());
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            Method insertMethod = findMethodByName(masterTile.getClass(), "insertStack", 2);
            if (insertMethod == null) {
                insertMethod = findMethodByName(masterTile.getClass(), "insertStack", -1);
            }
            if (insertMethod == null) {
                return 0;
            }
            final Method finalInsert = insertMethod;
            return depositMatchingSlots(inv, filter, movedByItem, stack -> {
                try {
                    int before = stack.getCount();
                    Object res = finalInsert.getParameterCount() == 2
                            ? finalInsert.invoke(masterTile, stack.copy(), Boolean.FALSE)
                            : finalInsert.invoke(masterTile, stack.copy());
                    int leftoverCount = (res instanceof Number n) ? n.intValue() : before;
                    return Math.max(0, before - leftoverCount);
                } catch (Throwable t) {
                    LOG.debug("[oalgomind] SSN deposit error: {}", t.toString());
                    return 0;
                }
            });
        }

        private static Object tryBuildSsnMatcher(Class<?> paramType, ItemStack stack) {
            if (paramType.isInstance(stack)) {
                return stack;
            }
            if (clsItemStackMatcherDefault != null && paramType.isAssignableFrom(clsItemStackMatcherDefault)) {
                try {
                    return clsItemStackMatcherDefault.getConstructor(ItemStack.class).newInstance(stack);
                } catch (Throwable ignored) {
                }
            }
            try {
                var ctor = paramType.getConstructor(ItemStack.class);
                return ctor.newInstance(stack);
            } catch (Throwable ignored) {
            }
            try {
                var ctor = paramType.getConstructor(ItemStack.class, boolean.class, boolean.class);
                return ctor.newInstance(stack, Boolean.FALSE, Boolean.TRUE);
            } catch (Throwable ignored) {
            }
            return null;
        }
    }

    // =========================================================================
    // Reflection Backend 4: Storage Drawers Fallback (Zero Hard Dependency)
    // =========================================================================

    private static final class StorageDrawersReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;
        private static Class<?> clsDrawerGroup;

        private final Object group;

        private StorageDrawersReflectBackend(Object group) {
            this.group = group;
        }

        @SuppressWarnings({"unchecked", "rawtypes"})
        private static void ensureInit() {
            if (initialized) {
                return;
            }
            synchronized (StorageDrawersReflectBackend.class) {
                if (initialized) {
                    return;
                }
                clsDrawerGroup = tryLoadClass("com.jaquadro.minecraft.storagedrawers.api.storage.IDrawerGroup");
                available = clsDrawerGroup != null;
                initialized = true;
            }
        }

        static StorageAdapter tryCreate(BlockEntity be) {
            ensureInit();
            if (!available || be == null) {
                return null;
            }
            try {
                if (clsDrawerGroup.isInstance(be)) {
                    return new StorageDrawersReflectBackend(be);
                }
                Object group = invokeZeroArg(be, "getGroup");
                if (group != null && clsDrawerGroup.isInstance(group)) {
                    return new StorageDrawersReflectBackend(group);
                }
            } catch (Throwable ignored) {
            }
            return null;
        }

        @Override
        public String backendName() {
            return BACKEND_STORAGE_DRAWERS;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            try {
                int count = (int) toLong(invokeZeroArg(group, "getDrawerCount"));
                Method getDrawer = findMethodByName(group.getClass(), "getDrawer", 1);
                if (getDrawer == null) {
                    return Map.of();
                }
                for (int i = 0; i < count; i++) {
                    Object drawer = getDrawer.invoke(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Object proto = invokeZeroArg(drawer, "getStoredItemPrototype");
                    int stored = (int) toLong(invokeZeroArg(drawer, "getStoredItemCount"));
                    if (proto instanceof ItemStack st && !st.isEmpty() && stored > 0 && matchesStackQuery(st, queryFilter)) {
                        String id = itemIdOf(st);
                        if (!id.isEmpty() && (counts.containsKey(id) || counts.size() < maxUnique)) {
                            counts.merge(id, stored, CompanionStorageNetworkBridge::safeAdd);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] StorageDrawers listStock error: {}", t.toString());
            }
            Map<String, StockEntry> out = new LinkedHashMap<>(counts.size());
            for (Map.Entry<String, Integer> e : counts.entrySet()) {
                out.put(e.getKey(), new StockEntry(e.getKey(), e.getValue(), false));
            }
            return out;
        }

        @Override
        public int countMatching(String queryFilter) {
            int total = 0;
            for (StockEntry e : listStock(queryFilter, 128).values()) {
                total = safeAdd(total, e.count());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            try {
                int count = (int) toLong(invokeZeroArg(group, "getDrawerCount"));
                Method getDrawer = findMethodByName(group.getClass(), "getDrawer", 1);
                if (getDrawer == null) {
                    return 0;
                }
                for (int i = 0; i < count && remaining > 0; i++) {
                    Object drawer = getDrawer.invoke(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Object protoObj = invokeZeroArg(drawer, "getStoredItemPrototype");
                    int stored = (int) toLong(invokeZeroArg(drawer, "getStoredItemCount"));
                    if (!(protoObj instanceof ItemStack proto) || proto.isEmpty() || stored <= 0
                            || !matchesStackQuery(proto, queryFilter)) {
                        continue;
                    }
                    Method setCount = findMethodByName(drawer.getClass(), "setStoredItemCount", 1);
                    if (setCount == null) {
                        continue;
                    }
                    int want = Math.min(remaining, Math.min(stored, computeInventorySpaceFor(inv, proto, remaining)));
                    if (want <= 0) {
                        continue;
                    }
                    String id = itemIdOf(proto);
                    int left = want;
                    int maxStack = Math.max(1, proto.getMaxStackSize());
                    int accepted = 0;
                    while (left > 0) {
                        int chunk = Math.min(left, maxStack);
                        ItemStack leftover = inv.addItem(proto.copyWithCount(chunk));
                        accepted += (chunk - leftover.getCount());
                        if (!leftover.isEmpty()) {
                            break;
                        }
                        left -= chunk;
                    }
                    if (accepted > 0) {
                        setCount.invoke(drawer, stored - accepted);
                        moved += accepted;
                        remaining -= accepted;
                        if (!id.isEmpty()) {
                            movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] StorageDrawers withdraw error: {}", t.toString());
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            Method getDrawer = findMethodByName(group.getClass(), "getDrawer", 1);
            if (getDrawer == null) {
                return 0;
            }
            int count = (int) toLong(invokeZeroArg(group, "getDrawerCount"));
            return depositMatchingSlots(inv, filter, movedByItem, stack -> {
                int remaining = stack.getCount();
                int totalInserted = 0;
                try {
                    for (int i = 0; i < count && remaining > 0; i++) {
                        Object drawer = getDrawer.invoke(group, i);
                        if (drawer == null) {
                            continue;
                        }
                        Object protoObj = invokeZeroArg(drawer, "getStoredItemPrototype");
                        int stored = (int) toLong(invokeZeroArg(drawer, "getStoredItemCount"));
                        int maxCap = (int) toLong(invokeZeroArg(drawer, "getMaxCapacity"));
                        if (protoObj instanceof ItemStack proto && !proto.isEmpty()
                                && ItemStack.isSameItemSameComponents(proto, stack) && maxCap > stored) {
                            Method setCount = findMethodByName(drawer.getClass(), "setStoredItemCount", 1);
                            if (setCount != null) {
                                int ins = Math.min(remaining, maxCap - stored);
                                setCount.invoke(drawer, stored + ins);
                                remaining -= ins;
                                totalInserted += ins;
                            }
                        }
                    }
                } catch (Throwable t) {
                    LOG.debug("[oalgomind] StorageDrawers deposit error: {}", t.toString());
                }
                return totalInserted;
            });
        }
    }

    // =========================================================================
    // Internal ItemStack, Inventory, and Reflection Utilities
    // =========================================================================

        private static boolean matchesStackQuery(ItemStack stack, String query) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (query == null || query.isBlank()) {
            return true;
        }
        String id = itemIdOf(stack);
        String name = stack.getHoverName().getString();
        Set<String> tags = null;
        if (query.trim().startsWith("#")) {
            Set<String> collected = new HashSet<>();
            try {
                stack.tags().forEach(t -> collected.add(t.location().toString()));
            } catch (Throwable ignored) {
            }
            tags = collected;
        }
        return matchesStorageQuery(id, name, tags, query);
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Item item = stack.getItem();
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return key != null ? key.toString().toLowerCase(Locale.ROOT) : "";
    }

    private static int computeInventorySpaceFor(CompanionInventory inv, ItemStack sample, int cap) {
        if (inv == null || sample == null || sample.isEmpty() || cap <= 0) {
            return 0;
        }
        int maxStack = Math.max(1, Math.min(sample.getMaxStackSize(), inv.getMainContainer().getMaxStackSize()));
        int space = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE && space < cap; i++) {
            ItemStack cur = inv.getItem(i);
            if (cur.isEmpty()) {
                space += maxStack;
            } else if (ItemStack.isSameItemSameComponents(cur, sample)) {
                space += Math.max(0, maxStack - cur.getCount());
            }
        }
        return Math.min(space, cap);
    }

    private static boolean shouldDepositOffhandStack(String filter, ItemStack offhand) {
        if (offhand == null || offhand.isEmpty() || filter == null || filter.isBlank()) {
            return false;
        }
        String id = itemIdOf(offhand);
        String name = offhand.getHoverName().getString();
        Set<String> tags = null;
        if (filter.trim().startsWith("#")) {
            Set<String> collected = new HashSet<>();
            try {
                offhand.tags().forEach(t -> collected.add(t.location().toString()));
            } catch (Throwable ignored) {
            }
            tags = collected;
        }
        return shouldDepositOffhand(filter, id, name, tags);
    }

    private static int depositMatchingSlots(
            CompanionInventory inv,
            String filter,
            Map<String, Integer> movedByItem,
            java.util.function.ToIntFunction<ItemStack> inserter
    ) {
        int moved = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !matchesStackQuery(stack, filter)) {
                continue;
            }
            String id = itemIdOf(stack);
            int inserted = Math.min(stack.getCount(), Math.max(0, inserter.applyAsInt(stack)));
            if (inserted > 0) {
                stack.shrink(inserted);
                inv.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                moved += inserted;
                if (!id.isEmpty()) {
                    movedByItem.merge(id, inserted, CompanionStorageNetworkBridge::safeAdd);
                }
            }
        }
        ItemStack offhand = inv.getOffHand();
        if (shouldDepositOffhandStack(filter, offhand)) {
            String id = itemIdOf(offhand);
            int inserted = Math.min(offhand.getCount(), Math.max(0, inserter.applyAsInt(offhand)));
            if (inserted > 0) {
                offhand.shrink(inserted);
                inv.setOffHand(offhand.isEmpty() ? ItemStack.EMPTY : offhand);
                moved += inserted;
                if (!id.isEmpty()) {
                    movedByItem.merge(id, inserted, CompanionStorageNetworkBridge::safeAdd);
                }
            }
        }
        return moved;
    }

    private static boolean hasAnyMatchingInInventory(CompanionInventory inv, String query) {
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesStackQuery(st, query)) {
                return true;
            }
        }
        return shouldDepositOffhandStack(query, inv.getOffHand());
    }

    private static ItemStack insertIntoVanillaContainer(Container container, ItemStack stack) {
        ItemStack remaining = stack.copy();
        int size = container.getContainerSize();
        for (int i = 0; i < size && !remaining.isEmpty(); i++) {
            ItemStack cur = container.getItem(i);
            if (!cur.isEmpty() && ItemStack.isSameItemSameComponents(cur, remaining)) {
                int space = Math.min(cur.getMaxStackSize(), container.getMaxStackSize()) - cur.getCount();
                if (space > 0) {
                    int move = Math.min(space, remaining.getCount());
                    cur.grow(move);
                    remaining.shrink(move);
                    container.setItem(i, cur);
                }
            }
        }
        for (int i = 0; i < size && !remaining.isEmpty(); i++) {
            if (container.getItem(i).isEmpty() && container.canPlaceItem(i, remaining)) {
                int move = Math.min(remaining.getMaxStackSize(), container.getMaxStackSize());
                move = Math.min(move, remaining.getCount());
                container.setItem(i, remaining.copyWithCount(move));
                remaining.shrink(move);
            }
        }
        return remaining.isEmpty() ? ItemStack.EMPTY : remaining;
    }

    private static Class<?> tryLoadClass(String name) {
        try {
            return Class.forName(name);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Method findMethodByName(Class<?> cls, String name, int paramCount) {
        if (cls == null || name == null) {
            return null;
        }
        for (Method m : cls.getMethods()) {
            if (m.getName().equals(name) && (paramCount < 0 || m.getParameterCount() == paramCount)) {
                return m;
            }
        }
        return null;
    }

    private static Object invokeZeroArg(Object target, String methodName) {
        if (target == null || methodName == null) {
            return null;
        }
        try {
            Method m = target.getClass().getMethod(methodName);
            return m.invoke(target);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static long toLong(Object obj) {
        if (obj instanceof Number n) {
            return n.longValue();
        }
        return 0L;
    }

    private static int safeAdd(int a, int b) {
        long sum = (long) a + (long) b;
        return sum > Integer.MAX_VALUE ? Integer.MAX_VALUE : (int) Math.max(0L, sum);
    }

    private static int clamp(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
