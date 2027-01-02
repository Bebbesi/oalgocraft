package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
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
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.ToIntFunction;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Container;
import net.minecraft.world.WorldlyContainer;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.entity.AbstractFurnaceBlockEntity;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BrewingStandBlockEntity;
import net.minecraft.world.level.block.entity.BrushableBlockEntity;
import net.minecraft.world.level.block.entity.CampfireBlockEntity;
import net.minecraft.world.level.block.entity.ChiseledBookShelfBlockEntity;
import net.minecraft.world.level.block.entity.CrafterBlockEntity;
import net.minecraft.world.level.block.entity.DecoratedPotBlockEntity;
import net.minecraft.world.level.block.entity.JukeboxBlockEntity;
import net.minecraft.world.level.block.entity.LecternBlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.ChestType;
import net.minecraft.world.level.chunk.LevelChunk;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.level.ChunkEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import net.neoforged.neoforge.event.level.block.BreakBlockEvent;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforge.transfer.transaction.Transaction;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Universal, zero-hard-dependency, strictly server-safe storage &amp; digital terminal bridge for
 * {@link OalgoCompanionEntity} on Minecraft 26.4 / NeoForge 26.4 / Java 25.
 * <p>
 * Wave 16 performance architecture:
 * <ul>
 *   <li>Zero-allocation ASCII case-insensitive {@link #matchesStorageQuery} and {@link #normalizeItemId}
 *       with an open-addressed bilingual alias lookup table (eliminating per-call {@code toLowerCase},
 *       {@code trim}, {@code split}, {@code replace}, and {@code substring} heap churn).</li>
 *   <li>{@link ClassValue}-cached {@link MethodHandle} metadata across AE2, RS2, SSN, Sophisticated
 *       Storage, and Storage Drawers — resolved once per runtime class with zero-boxing primitive
 *       handles and public-interface unreflection.</li>
 *   <li>Chunk {@link LevelChunk#getBlockEntities()} enumeration backed by a short-TTL spatial
 *       chest/terminal cache with clean block-change, chunk-unload, and level-unload invalidation
 *       plus per-hit liveness verification.</li>
 *   <li>Single-pass batch multi-item withdrawal ({@link #withdrawBatchFromNearbyStorage}) and
 *       batch deposit ({@link #depositBatchToNearbyStorage}) so multi-ingredient crafting and
 *       building never re-scan a 24-block radius per ingredient.</li>
 * </ul>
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
    public static final long SPATIAL_CACHE_TTL_TICKS = 40L;
    private static final long SPATIAL_CACHE_TTL_MS = 2_000L;
    private static final int SPATIAL_CACHE_MAX_REGIONS = 32;
    private static final int SPATIAL_CACHE_OVERSCAN = 2;
    private static final int MAX_STOCK_MAP_CONTAINERS = 96;
    private static final int MAX_STOCK_MAP_ITEMS_PER_BACKEND = 512;
    private static final int MAX_Y_SPAN = 12;
    private static final int ITEM_ID_CACHE_CAP = 32_768;

    public static final String BACKEND_AE2 = "ae2";
    public static final String BACKEND_RS2 = "refined_storage";
    public static final String BACKEND_SSN = "simple_storage_network";
    public static final String BACKEND_DOUBLE_CHEST = "double_chest";
    public static final String BACKEND_VANILLA_CONTAINER = "vanilla_container";
    public static final String BACKEND_NEOFORGE_CAPABILITY = "neoforge_capability";
    public static final String BACKEND_STORAGE_DRAWERS = "storage_drawers";
    public static final String BACKEND_SOPHISTICATED_STORAGE = "sophisticated_storage";

    private static final Direction[] PROBE_DIRECTIONS = {
            null, Direction.UP, Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST, Direction.DOWN
    };

    // =========================================================================
    // Heuristic Tag Codes & Open-Addressed Zero-Alloc Bilingual Alias Table
    // =========================================================================

    private static final int HEURISTIC_NONE = 0;
    private static final int HEURISTIC_PLANKS = 1;
    private static final int HEURISTIC_LOGS = 2;
    private static final int HEURISTIC_COALS = 3;
    private static final int HEURISTIC_WOOL = 4;
    private static final int HEURISTIC_INGOTS = 5;
    private static final int HEURISTIC_ORES = 6;
    private static final int HEURISTIC_STONES = 7;

    private static final int ALIAS_TABLE_SIZE = 256;
    private static final int ALIAS_TABLE_MASK = ALIAS_TABLE_SIZE - 1;
    private static final String[] ALIAS_TABLE_KEYS = new String[ALIAS_TABLE_SIZE];
    private static final AliasTarget[][] ALIAS_TABLE_VALUES = new AliasTarget[ALIAS_TABLE_SIZE][];
    private static final int MIN_ALIAS_LEN;
    private static final int MAX_ALIAS_LEN;

    private static final class AliasTarget {
        final String value;
        final boolean isTag;
        final boolean tagHasColon;
        final int heuristic;
        final long asciiMask;

        AliasTarget(String value, boolean isTag) {
            this.value = value;
            this.isTag = isTag;
            this.tagHasColon = isTag && value.indexOf(':') >= 0;
            this.heuristic = isTag ? classifyHeuristicTag(value, 0, value.length()) : HEURISTIC_NONE;
            this.asciiMask = isTag ? 0L : computeAsciiCharMask(value, 0, value.length());
        }
    }

    private static long computeAsciiCharMask(String s, int start, int end) {
        long mask = 0L;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c < 0x80) {
                mask |= 1L << ((c | 0x20) & 63);
            }
        }
        return mask;
    }

    static {
        Map<String, List<String>> rawAliases = buildBilingualAliases();
        int minLen = Integer.MAX_VALUE;
        int maxLen = 0;
        for (Map.Entry<String, List<String>> entry : rawAliases.entrySet()) {
            String key = entry.getKey();
            int len = key.length();
            if (len < minLen) {
                minLen = len;
            }
            if (len > maxLen) {
                maxLen = len;
            }
            AliasTarget[] compiled = compileAliasTargets(entry.getValue());
            int slot = hashLowerSpan(key, 0, len) & ALIAS_TABLE_MASK;
            while (ALIAS_TABLE_KEYS[slot] != null) {
                slot = (slot + 1) & ALIAS_TABLE_MASK;
            }
            ALIAS_TABLE_KEYS[slot] = key;
            ALIAS_TABLE_VALUES[slot] = compiled;
        }
        MIN_ALIAS_LEN = minLen;
        MAX_ALIAS_LEN = maxLen;
    }

    private static AliasTarget[] compileAliasTargets(List<String> rawTargets) {
        // Deduplicate non-tag targets strictly subsumed by another shorter non-tag target in the
        // exact same alias list (e.g. "minecraft:iron_ingot" is strictly subsumed by "iron" under
        // substring matching, preserving an identical boolean truth table with fewer scans).
        List<String> literals = new ArrayList<>();
        List<String> tags = new ArrayList<>();
        for (String t : rawTargets) {
            if (t.startsWith("#")) {
                tags.add(t.substring(1));
            } else {
                literals.add(t);
            }
        }
        List<AliasTarget> out = new ArrayList<>(rawTargets.size());
        // Check literal substring targets BEFORE tag targets so common matches short-circuit
        // without touching itemTags.
        for (int i = 0; i < literals.size(); i++) {
            String candidate = literals.get(i);
            boolean subsumed = false;
            for (int j = 0; j < literals.size(); j++) {
                if (i == j) {
                    continue;
                }
                String other = literals.get(j);
                if (other.length() < candidate.length() && candidate.contains(other)) {
                    subsumed = true;
                    break;
                }
            }
            if (!subsumed) {
                out.add(new AliasTarget(candidate, false));
            }
        }
        for (String tag : tags) {
            out.add(new AliasTarget(tag, true));
        }
        return out.toArray(new AliasTarget[0]);
    }

    // Bounded Item -> normalized registry ID cache (eliminates repeated Identifier.toString() concat)
    private static final ConcurrentHashMap<Item, String> ITEM_ID_CACHE = new ConcurrentHashMap<>(512);

    // Fixed-size direct-mapped compiled query cache (64 slots, immutable entries, 0 B steady-state alloc)
    private static final int QUERY_CACHE_MASK = 63;
    private static final CompiledQuery[] QUERY_CACHE = new CompiledQuery[QUERY_CACHE_MASK + 1];
    private static volatile CompiledQuery LAST_COMPILED_QUERY;

    private static final class CompiledQuery {
        final String raw;
        final boolean isWildcard;
        final boolean isTag;
        final String tagLower;
        final boolean tagHasColon;
        final int tagHeuristic;
        final AliasTarget[] aliasTargets;
        final boolean hasSpace;
        final String underscoredLower;
        final String[] tokensLower;
        final String queryLower;
        final long queryAsciiMask;

        private CompiledQuery(
                String raw, boolean isWildcard, boolean isTag,
                String tagLower, boolean tagHasColon, int tagHeuristic,
                AliasTarget[] aliasTargets, boolean hasSpace,
                String underscoredLower, String[] tokensLower,
                String queryLower, long queryAsciiMask
        ) {
            this.raw = raw;
            this.isWildcard = isWildcard;
            this.isTag = isTag;
            this.tagLower = tagLower;
            this.tagHasColon = tagHasColon;
            this.tagHeuristic = tagHeuristic;
            this.aliasTargets = aliasTargets;
            this.hasSpace = hasSpace;
            this.underscoredLower = underscoredLower;
            this.tokensLower = tokensLower;
            this.queryLower = queryLower;
            this.queryAsciiMask = queryAsciiMask;
        }

        static CompiledQuery compile(String rawQuery) {
            int lenRaw = rawQuery.length();
            int qStart = rawQuery.charAt(0) <= ' ' ? trimStart(rawQuery) : 0;
            int qEnd = rawQuery.charAt(lenRaw - 1) <= ' ' ? trimEnd(rawQuery, qStart) : lenRaw;
            if (qStart >= qEnd || (rawQuery.charAt(qStart) >= 0x80 && rawQuery.isBlank())) {
                return new CompiledQuery(rawQuery, true, false, "", false, HEURISTIC_NONE,
                        null, false, "", null, "", 0L);
            }
            int qLen = qEnd - qStart;
            if (isWildcardSpan(rawQuery, qStart, qEnd, qLen)) {
                return new CompiledQuery(rawQuery, true, false, "", false, HEURISTIC_NONE,
                        null, false, "", null, "", 0L);
            }
            if (rawQuery.charAt(qStart) == '#') {
                int tStart = qStart + 1;
                while (tStart < qEnd && rawQuery.charAt(tStart) <= ' ') {
                    tStart++;
                }
                int tEnd = qEnd;
                while (tEnd > tStart && rawQuery.charAt(tEnd - 1) <= ' ') {
                    tEnd--;
                }
                if (tStart >= tEnd || (rawQuery.charAt(tStart) >= 0x80 && rawQuery.substring(tStart, tEnd).isBlank())) {
                    return new CompiledQuery(rawQuery, false, true, "", false, HEURISTIC_NONE,
                            null, false, "", null, "", 0L);
                }
                if (rawQuery.charAt(tStart) == '#') {
                    tStart++;
                }
                String tagLow = rawQuery.substring(tStart, tEnd).toLowerCase(Locale.ROOT);
                boolean tagColon = tagLow.indexOf(':') >= 0;
                int heur = classifyHeuristicTag(tagLow, 0, tagLow.length());
                return new CompiledQuery(rawQuery, false, true, tagLow, tagColon, heur,
                        null, false, "", null, "", 0L);
            }

            String qLow = (qStart == 0 && qEnd == lenRaw ? rawQuery : rawQuery.substring(qStart, qEnd))
                    .toLowerCase(Locale.ROOT);
            boolean hasColon = qLow.indexOf(':') >= 0;
            boolean hasSpace = qLow.indexOf(' ') >= 0;
            AliasTarget[] aliases = null;
            if (!hasSpace && !hasColon && qLow.length() >= MIN_ALIAS_LEN && qLow.length() <= MAX_ALIAS_LEN) {
                aliases = lookupBilingualAlias(qLow, 0, qLow.length(), qLow.length(),
                        hashLowerSpan(qLow, 0, qLow.length()));
            }
            String underscored = "";
            String[] tokens = null;
            if (hasSpace) {
                underscored = qLow.replace(' ', '_');
                List<String> tokList = new ArrayList<>(4);
                int pos = 0;
                int n = qLow.length();
                while (pos < n) {
                    while (pos < n && isRegexWhitespace(qLow.charAt(pos))) {
                        pos++;
                    }
                    if (pos >= n) {
                        break;
                    }
                    int s = pos;
                    while (pos < n && !isRegexWhitespace(qLow.charAt(pos))) {
                        pos++;
                    }
                    tokList.add(qLow.substring(s, pos));
                }
                tokens = tokList.toArray(new String[0]);
            }
            long qMask = computeAsciiCharMask(qLow, 0, qLow.length());
            return new CompiledQuery(rawQuery, false, false, "", false, HEURISTIC_NONE,
                    aliases, hasSpace, underscored, tokens, qLow, qMask);
        }
    }

    private static CompiledQuery resolveCompiledQuery(String rawQuery) {
        CompiledQuery last = LAST_COMPILED_QUERY;
        if (last != null && last.raw == rawQuery) {
            return last;
        }
        int slot = rawQuery.hashCode() & QUERY_CACHE_MASK;
        CompiledQuery cached = QUERY_CACHE[slot];
        if (cached != null && (cached.raw == rawQuery || cached.raw.equals(rawQuery))) {
            LAST_COMPILED_QUERY = cached;
            return cached;
        }
        CompiledQuery compiled = CompiledQuery.compile(rawQuery);
        QUERY_CACHE[slot] = compiled;
        LAST_COMPILED_QUERY = compiled;
        return compiled;
    }

    // Short-TTL spatial chest/terminal cache + lazy NeoForge event invalidation hook
    private static final SpatialEndpointCache<CachedStorageBlock> SPATIAL_CACHE =
            new SpatialEndpointCache<>(SPATIAL_CACHE_TTL_TICKS, SPATIAL_CACHE_TTL_MS, SPATIAL_CACHE_MAX_REGIONS);
    private static final AtomicBoolean EVENT_HOOKS_REGISTERED = new AtomicBoolean(false);

    // =========================================================================
    // ClassValue-Cached MethodHandle Reflection Engine (AE2/RS2/SSN/Soph/Drawer)
    // =========================================================================

    private static final MethodHandles.Lookup PUBLIC_LOOKUP = MethodHandles.publicLookup();
    private static final ClassValue<ReflectClassMeta> REFLECT_META = new ClassValue<>() {
        @Override
        protected ReflectClassMeta computeValue(Class<?> type) {
            return ReflectClassMeta.analyze(type);
        }
    };

    private static final ClassValue<SsnMatcherFactory> SSN_MATCHER_FACTORY_CACHE = new ClassValue<>() {
        @Override
        protected SsnMatcherFactory computeValue(Class<?> paramType) {
            return SsnMatcherFactory.resolve(paramType);
        }
    };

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
     * Pure-Java batch withdrawal request entry.
     */
    public record BatchWithdrawRequest(String query, int count) {
    }

    /**
     * Pure-Java batch withdrawal allocation entry returned by {@link #planBatchWithdrawFromSnapshots}.
     */
    public record BatchWithdrawAllocation(
            String query,
            int x,
            int y,
            int z,
            String backend,
            int take
    ) {
    }

    /**
     * Pure-Java batch deposit allocation entry returned by {@link #planBatchDepositToSnapshots}.
     */
    public record BatchDepositAllocation(
            String itemId,
            int x,
            int y,
            int z,
            String backend,
            int put
    ) {
    }

    /**
     * Pure-Java endpoint snapshot used for single-pass batch planning and unit tests.
     */
    public record StorageEndpointSnapshot(
            int x,
            int y,
            int z,
            String backend,
            double distance,
            boolean isTerminal,
            boolean hasSpace,
            Map<String, Integer> stock
    ) {
    }

    /**
     * Normalizes an item ID to lowercase {@code namespace:path} (defaults to {@code minecraft:}).
     * Preserves {@code #tag} queries as lowercase. Zero-allocation fast path when already normalized.
     */
    public static String normalizeItemId(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        int start = raw.charAt(0) <= ' ' ? trimStart(raw) : 0;
        int end = raw.charAt(len - 1) <= ' ' ? trimEnd(raw, start) : len;
        if (start >= end) {
            return "";
        }
        boolean hasUpper = false;
        boolean hasColon = false;
        for (int i = start; i < end; i++) {
            char c = raw.charAt(i);
            if (c == ':') {
                hasColon = true;
            } else if ((c >= 'A' && c <= 'Z') || (c >= 0x80 && Character.isUpperCase(c))) {
                hasUpper = true;
            }
        }
        boolean isTag = raw.charAt(start) == '#';
        if (!hasUpper && start == 0 && end == len) {
            return (isTag || hasColon) ? raw : ("minecraft:" + raw);
        }
        String sub = (start == 0 && end == len) ? raw : raw.substring(start, end);
        if (hasUpper) {
            sub = sub.toLowerCase(Locale.ROOT);
        }
        return (isTag || hasColon) ? sub : ("minecraft:" + sub);
    }

    /**
     * Returns true if {@code backend} is a digital storage network terminal (AE2, RS2, SSN).
     */
    public static boolean isTerminalBackend(String backend) {
        if (backend == null || backend.isEmpty()) {
            return false;
        }
        return switch (backend.charAt(0)) {
            case 'a' -> backend == BACKEND_AE2 || BACKEND_AE2.equals(backend);
            case 'r' -> backend == BACKEND_RS2 || BACKEND_RS2.equals(backend);
            case 's' -> backend == BACKEND_SSN || BACKEND_SSN.equals(backend);
            default -> false;
        };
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
        return (compareBlockPos(posA, posB) <= 0 ? posA : posB).asLong();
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
     * Pure-Java zero-allocation universal item query matcher supporting:
     * <ul>
     *   <li>Blank / {@code "*"} / {@code "all"} / {@code "tutto"} / {@code "everything"} wildcards</li>
     *   <li>Exact registry ID ({@code minecraft:iron_ingot}), path-only ({@code iron_ingot}), and substring match</li>
     *   <li>Item tag queries ({@code #minecraft:planks}, {@code #c:ingots/iron}, {@code #logs})</li>
     *   <li>Italian &amp; English bilingual resource aliases ({@code ferro}, {@code legno}, {@code assi},
     *       {@code pietra}, {@code carbone}, {@code diamante}, {@code oro}, {@code rame}, {@code cibo}, etc.)</li>
     *   <li>Multi-word space/underscore token queries ({@code "oak planks"} -&gt; {@code "minecraft:oak_planks"})</li>
     * </ul>
     */
    public static boolean matchesStorageQuery(
            String itemId,
            String displayName,
            Set<String> itemTags,
            String rawQuery
    ) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        int fLenRaw = itemId.length();
        int fStart = itemId.charAt(0) <= ' ' ? trimStart(itemId) : 0;
        int fEnd = itemId.charAt(fLenRaw - 1) <= ' ' ? trimEnd(itemId, fStart) : fLenRaw;
        if (fStart >= fEnd || (itemId.charAt(fStart) >= 0x80 && itemId.isBlank())) {
            return false;
        }

        if (rawQuery == null || rawQuery.isEmpty()) {
            return true;
        }
        CompiledQuery cq = resolveCompiledQuery(rawQuery);
        if (cq.isWildcard) {
            return true;
        }

        // #tag query (never touches displayName; uses O(1) Set.contains fast-path when colon present)
        if (cq.isTag) {
            if (cq.tagLower.isEmpty()) {
                return false;
            }
            return matchesPreparsedTagFast(itemId, fStart, fEnd, itemTags,
                    cq.tagLower, cq.tagHasColon, cq.tagHeuristic);
        }

        long itemMask = 0L;
        boolean maskComputed = false;

        // Pre-resolved bilingual alias targets
        AliasTarget[] aliasTargets = cq.aliasTargets;
        if (aliasTargets != null) {
            if (aliasTargets.length == 1) {
                AliasTarget target = aliasTargets[0];
                if (target.isTag) {
                    if (matchesPreparsedTagFast(itemId, fStart, fEnd, itemTags,
                            target.value, target.tagHasColon, target.heuristic)) {
                        return true;
                    }
                } else if (containsLower(itemId, fStart, fEnd, target.value)) {
                    return true;
                }
            } else {
                // 64-bit ASCII bloom bitmask rejects non-matching multi-target aliases (e.g. "cibo")
                // in a single bitwise AND before scanning characters.
                itemMask = computeAsciiCharMask(itemId, fStart, fEnd);
                maskComputed = true;
                for (int i = 0; i < aliasTargets.length; i++) {
                    AliasTarget target = aliasTargets[i];
                    if (target.isTag) {
                        if (matchesPreparsedTagFast(itemId, fStart, fEnd, itemTags,
                                target.value, target.tagHasColon, target.heuristic)) {
                            return true;
                        }
                    } else if ((itemMask & target.asciiMask) == target.asciiMask
                            && containsLower(itemId, fStart, fEnd, target.value)) {
                        return true;
                    }
                }
            }
        }

        // Multi-word space-separated tokens (e.g. "oak planks" -> "minecraft:oak_planks")
        if (cq.hasSpace) {
            if (containsLower(itemId, fStart, fEnd, cq.underscoredLower)) {
                return true;
            }
            int nStart = 0;
            int nEnd = 0;
            boolean allInName = false;
            if (displayName != null && !displayName.isEmpty()) {
                int nLenRaw = displayName.length();
                nStart = displayName.charAt(0) <= ' ' ? trimStart(displayName) : 0;
                nEnd = displayName.charAt(nLenRaw - 1) <= ' ' ? trimEnd(displayName, nStart) : nLenRaw;
                allInName = nStart < nEnd;
            }
            boolean allInFull = true;
            String[] tokens = cq.tokensLower;
            for (int i = 0; i < tokens.length; i++) {
                String tok = tokens[i];
                if (allInFull && !containsLower(itemId, fStart, fEnd, tok)) {
                    allInFull = false;
                }
                if (allInName && !containsLower(displayName, nStart, nEnd, tok)) {
                    allInName = false;
                }
                if (!allInFull && !allInName) {
                    return false;
                }
            }
            return true;
        }

        // Exact/path/substring match on full ID (subsumes exact full, exact path, and path.contains)
        String qLow = cq.queryLower;
        if ((!maskComputed || (itemMask & cq.queryAsciiMask) == cq.queryAsciiMask)
                && containsLower(itemId, fStart, fEnd, qLow)) {
            return true;
        }
        // Lazily check displayName only when itemId did not match and displayName is long enough
        int qLen = qLow.length();
        if (displayName == null || displayName.length() < qLen) {
            return false;
        }
        int nLenRaw = displayName.length();
        int nStart = displayName.charAt(0) <= ' ' ? trimStart(displayName) : 0;
        int nEnd = displayName.charAt(nLenRaw - 1) <= ' ' ? trimEnd(displayName, nStart) : nLenRaw;
        return (nEnd - nStart) >= qLen && containsLower(displayName, nStart, nEnd, qLow);
    }

    private static AliasTarget[] lookupBilingualAlias(String q, int qStart, int qEnd, int qLen, int qHash) {
        int slot = qHash & ALIAS_TABLE_MASK;
        while (true) {
            String key = ALIAS_TABLE_KEYS[slot];
            if (key == null) {
                return null;
            }
            if (key.length() == qLen && equalsLower(q, qStart, qEnd, key)) {
                return ALIAS_TABLE_VALUES[slot];
            }
            slot = (slot + 1) & ALIAS_TABLE_MASK;
        }
    }

    private static boolean matchesPreparsedTagFast(
            String full,
            int fStart,
            int fEnd,
            Set<String> itemTags,
            String lowerTag,
            boolean tagHasColon,
            int heuristic
    ) {
        if (itemTags != null && !itemTags.isEmpty()) {
            if (tagHasColon && itemTags.contains(lowerTag)) {
                return true;
            }
            int tagLen = lowerTag.length();
            for (String t : itemTags) {
                if (t == null || t.isEmpty()) {
                    continue;
                }
                int tLenRaw = t.length();
                int ts = t.charAt(0) <= ' ' ? trimStart(t) : 0;
                int te = t.charAt(tLenRaw - 1) <= ' ' ? trimEnd(t, ts) : tLenRaw;
                if (ts >= te) {
                    continue;
                }
                if (t.charAt(ts) == '#') {
                    ts++;
                }
                int curLen = te - ts;
                if (curLen == tagLen && equalsLower(t, ts, te, lowerTag)) {
                    return true;
                }
                if (!tagHasColon && curLen > tagLen
                        && t.charAt(te - tagLen - 1) == ':'
                        && equalsLower(t, te - tagLen, te, lowerTag)) {
                    return true;
                }
            }
        }
        if (heuristic == HEURISTIC_NONE) {
            return false;
        }
        int fColon = full.indexOf(':', fStart);
        int pStart = (fColon >= 0 && fColon < fEnd) ? (fColon + 1) : fStart;
        return matchesHeuristicTag(full, pStart, fEnd, heuristic);
    }

    private static int classifyHeuristicTag(String s, int start, int end) {
        return switch (end - start) {
            case 4 -> {
                if (equalsLower(s, start, end, "logs")) {
                    yield HEURISTIC_LOGS;
                }
                if (equalsLower(s, start, end, "wool")) {
                    yield HEURISTIC_WOOL;
                }
                if (equalsLower(s, start, end, "ores")) {
                    yield HEURISTIC_ORES;
                }
                yield HEURISTIC_NONE;
            }
            case 5 -> equalsLower(s, start, end, "coals") ? HEURISTIC_COALS : HEURISTIC_NONE;
            case 6 -> {
                if (equalsLower(s, start, end, "planks")) {
                    yield HEURISTIC_PLANKS;
                }
                if (equalsLower(s, start, end, "ingots")) {
                    yield HEURISTIC_INGOTS;
                }
                if (equalsLower(s, start, end, "stones")) {
                    yield HEURISTIC_STONES;
                }
                if (equalsLower(s, start, end, "c:ores")) {
                    yield HEURISTIC_ORES;
                }
                yield HEURISTIC_NONE;
            }
            case 8 -> {
                if (equalsLower(s, start, end, "c:ingots")) {
                    yield HEURISTIC_INGOTS;
                }
                if (equalsLower(s, start, end, "c:stones")) {
                    yield HEURISTIC_STONES;
                }
                yield HEURISTIC_NONE;
            }
            case 12 -> equalsLower(s, start, end, "forge:ingots") ? HEURISTIC_INGOTS : HEURISTIC_NONE;
            case 14 -> {
                if (equalsLower(s, start, end, "minecraft:logs")) {
                    yield HEURISTIC_LOGS;
                }
                if (equalsLower(s, start, end, "minecraft:wool")) {
                    yield HEURISTIC_WOOL;
                }
                if (equalsLower(s, start, end, "minecraft:ores")) {
                    yield HEURISTIC_ORES;
                }
                yield HEURISTIC_NONE;
            }
            case 15 -> equalsLower(s, start, end, "minecraft:coals") ? HEURISTIC_COALS : HEURISTIC_NONE;
            case 16 -> equalsLower(s, start, end, "minecraft:planks") ? HEURISTIC_PLANKS : HEURISTIC_NONE;
            default -> HEURISTIC_NONE;
        };
    }

    private static boolean matchesHeuristicTag(String full, int pStart, int fEnd, int heuristic) {
        return switch (heuristic) {
            case HEURISTIC_PLANKS -> endsWithLower(full, pStart, fEnd, "_planks")
                    || equalsLower(full, pStart, fEnd, "planks");
            case HEURISTIC_LOGS -> isModdedLogPath(full, pStart, fEnd);
            case HEURISTIC_COALS -> equalsLower(full, pStart, fEnd, "coal")
                    || equalsLower(full, pStart, fEnd, "charcoal");
            case HEURISTIC_WOOL -> endsWithLower(full, pStart, fEnd, "_wool");
            case HEURISTIC_INGOTS -> endsWithLower(full, pStart, fEnd, "_ingot");
            case HEURISTIC_ORES -> isModdedOrePath(full, pStart, fEnd);
            case HEURISTIC_STONES -> isStonePath(full, pStart, fEnd);
            default -> false;
        };
    }

    private static boolean isStonePath(String full, int pStart, int pEnd) {
        return switch (pEnd - pStart) {
            case 5 -> equalsLower(full, pStart, pEnd, "stone");
            case 7 -> equalsLower(full, pStart, pEnd, "diorite")
                    || equalsLower(full, pStart, pEnd, "granite");
            case 8 -> equalsLower(full, pStart, pEnd, "andesite");
            case 9 -> equalsLower(full, pStart, pEnd, "deepslate");
            case 11 -> equalsLower(full, pStart, pEnd, "cobblestone");
            case 17 -> equalsLower(full, pStart, pEnd, "cobbled_deepslate");
            default -> false;
        };
    }

    private static boolean isModdedLogPath(String full, int pStart, int pEnd) {
        if (pStart >= pEnd) {
            return false;
        }
        // Check positive suffixes first so 95%+ of non-log items reject before scanning 13 exclusions
        boolean positive = endsWithLower(full, pStart, pEnd, "_log")
                || endsWithLower(full, pStart, pEnd, "_wood")
                || endsWithLower(full, pStart, pEnd, "_stem")
                || endsWithLower(full, pStart, pEnd, "_hyphae")
                || equalsLower(full, pStart, pEnd, "log")
                || containsLower(full, pStart, pEnd, "_log_");
        if (!positive) {
            return false;
        }
        return !containsLower(full, pStart, pEnd, "catalog")
                && !containsLower(full, pStart, pEnd, "analog")
                && !containsLower(full, pStart, pEnd, "dialog")
                && !containsLower(full, pStart, pEnd, "waterlogged")
                && !containsLower(full, pStart, pEnd, "slab")
                && !containsLower(full, pStart, pEnd, "stairs")
                && !containsLower(full, pStart, pEnd, "fence")
                && !containsLower(full, pStart, pEnd, "door")
                && !containsLower(full, pStart, pEnd, "planks")
                && !containsLower(full, pStart, pEnd, "sapling")
                && !containsLower(full, pStart, pEnd, "leaves")
                && !containsLower(full, pStart, pEnd, "mushroom")
                && !containsLower(full, pStart, pEnd, "fungus");
    }

    private static boolean isModdedOrePath(String full, int pStart, int pEnd) {
        if (pStart >= pEnd) {
            return false;
        }
        return endsWithLower(full, pStart, pEnd, "_ore")
                || startsWithLower(full, pStart, pEnd, "ore_")
                || containsLower(full, pStart, pEnd, "_ore_")
                || equalsLower(full, pStart, pEnd, "ancient_debris");
    }

    private static boolean isWildcardSpan(String s, int start, int end, int len) {
        return switch (len) {
            case 1 -> s.charAt(start) == '*';
            case 3 -> equalsLower(s, start, end, "all");
            case 5 -> equalsLower(s, start, end, "tutto");
            case 10 -> equalsLower(s, start, end, "everything");
            default -> false;
        };
    }

    // ---- Zero-Allocation ASCII / Unicode Span Primitives ----

    private static int trimStart(String s) {
        int len = s.length();
        int i = 0;
        while (i < len && s.charAt(i) <= ' ') {
            i++;
        }
        return i;
    }

    private static int trimEnd(String s, int start) {
        int i = s.length();
        while (i > start && s.charAt(i - 1) <= ' ') {
            i--;
        }
        return i;
    }

    private static char foldLower(char c) {
        if (c < 0x80) {
            return (c >= 'A' && c <= 'Z') ? (char) (c | 0x20) : c;
        }
        return Character.toLowerCase(c);
    }

    private static boolean isRegexWhitespace(char c) {
        return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == 0x0B;
    }

    private static int hashLowerSpan(String s, int start, int end) {
        int h = 0;
        for (int i = start; i < end; i++) {
            h = 31 * h + foldLower(s.charAt(i));
        }
        return h;
    }

    private static boolean equalsLower(String s, int start, int end, String lowerLiteral) {
        int len = lowerLiteral.length();
        if ((end - start) != len) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char sc = s.charAt(start + i);
            char lc = lowerLiteral.charAt(i);
            if (sc != lc && (lc < 'a' || lc > 'z' ? foldLower(sc) != lc : (sc | 0x20) != lc)) {
                return false;
            }
        }
        return true;
    }

    private static boolean equalsIgnoreCaseSpan(
            String a, int aStart, int aEnd,
            String b, int bStart, int bEnd
    ) {
        int len = aEnd - aStart;
        if (len != (bEnd - bStart)) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char ca = a.charAt(aStart + i);
            char cb = b.charAt(bStart + i);
            if (ca != cb && foldLower(ca) != foldLower(cb)) {
                return false;
            }
        }
        return true;
    }

    private static boolean startsWithLower(String s, int start, int end, String lowerPrefix) {
        int len = lowerPrefix.length();
        if ((end - start) < len) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char sc = s.charAt(start + i);
            char lc = lowerPrefix.charAt(i);
            if (sc != lc && (lc < 'a' || lc > 'z' || (sc | 0x20) != lc)) {
                return false;
            }
        }
        return true;
    }

    private static boolean endsWithLower(String s, int start, int end, String lowerSuffix) {
        int len = lowerSuffix.length();
        int offset = end - len;
        if (offset < start) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char sc = s.charAt(offset + i);
            char lc = lowerSuffix.charAt(i);
            if (sc != lc && (lc < 'a' || lc > 'z' || (sc | 0x20) != lc)) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsLower(String hay, int hStart, int hEnd, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        int limit = hEnd - nLen;
        if (limit < hStart) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        int lastOff = nLen - 1;
        char last = lowerNeedle.charAt(lastOff);
        boolean lastLetter = last >= 'a' && last <= 'z';
        if (first >= 'a' && first <= 'z') {
            for (int i = hStart; i <= limit; i++) {
                if ((hay.charAt(i) | 0x20) == first) {
                    if (lastOff > 0) {
                        char hl = hay.charAt(i + lastOff);
                        if (hl != last && (!lastLetter ? foldLower(hl) != last : (hl | 0x20) != last)) {
                            continue;
                        }
                    }
                    int j = 1;
                    while (j < lastOff) {
                        char hc = hay.charAt(i + j);
                        char nc = lowerNeedle.charAt(j);
                        if (hc != nc && (nc < 'a' || nc > 'z' ? foldLower(hc) != nc : (hc | 0x20) != nc)) {
                            break;
                        }
                        j++;
                    }
                    if (j >= lastOff) {
                        return true;
                    }
                }
            }
            return false;
        }
        char firstUpper = first >= 0x80 ? Character.toUpperCase(first) : first;
        for (int i = hStart; i <= limit; i++) {
            char c = hay.charAt(i);
            if (c == first || c == firstUpper) {
                if (lastOff > 0) {
                    char hl = hay.charAt(i + lastOff);
                    if (hl != last && (!lastLetter ? foldLower(hl) != last : (hl | 0x20) != last)) {
                        continue;
                    }
                }
                int j = 1;
                while (j < lastOff) {
                    char hc = hay.charAt(i + j);
                    char nc = lowerNeedle.charAt(j);
                    if (hc != nc && (nc < 'a' || nc > 'z' ? foldLower(hc) != nc : (hc | 0x20) != nc)) {
                        break;
                    }
                    j++;
                }
                if (j >= lastOff) {
                    return true;
                }
            }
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
        if (filter == null || filter.isEmpty() || offhandItemId == null || offhandItemId.isEmpty()) {
            return false;
        }
        int qStart = trimStart(filter);
        int qEnd = trimEnd(filter, qStart);
        if (qStart >= qEnd || (filter.charAt(qStart) >= 0x80 && filter.isBlank())) {
            return false;
        }
        if (isWildcardSpan(filter, qStart, qEnd, qEnd - qStart)) {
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
        List<WithdrawAllocation> plan = new ArrayList<>(Math.min(sources.size(), 16));
        for (int i = 0, n = sources.size(); i < n && remaining > 0; i++) {
            StorageSourceAmount src = sources.get(i);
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
     *   <li>Containers with available space before full containers.</li>
     *   <li>When {@code preferTerminals}: AE2 &gt; RS2 &gt; SSN &gt; containers.</li>
     *   <li>When {@code preferMatchingStock}: containers already holding matching items before others.</li>
     *   <li>Nearest distance, then higher available stock, then deterministic coordinate tie-breaker.</li>
     * </ol>
     */
    private static final Comparator<StorageCandidate> CMP_TERM_MATCH = (a, b) -> compareCandidatesNoPref(a, b, true, true);
    private static final Comparator<StorageCandidate> CMP_TERM_NOMATCH = (a, b) -> compareCandidatesNoPref(a, b, true, false);
    private static final Comparator<StorageCandidate> CMP_NOTERM_MATCH = (a, b) -> compareCandidatesNoPref(a, b, false, true);
    private static final Comparator<StorageCandidate> CMP_NOTERM_NOMATCH = (a, b) -> compareCandidatesNoPref(a, b, false, false);

    private static int compareCandidatesNoPref(
            StorageCandidate a, StorageCandidate b,
            boolean preferTerminals, boolean preferMatchingStock
    ) {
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
    }

    public static List<StorageCandidate> rankStorageBackends(
            List<StorageCandidate> candidates,
            boolean preferTerminals,
            boolean preferMatchingStock,
            BlockPos preferredPosOpt
    ) {
        if (candidates == null || candidates.isEmpty()) {
            return List.of();
        }
        if (candidates.size() == 1) {
            return List.of(candidates.get(0));
        }
        List<StorageCandidate> sorted = new ArrayList<>(candidates);
        if (preferredPosOpt == null) {
            Comparator<StorageCandidate> cmp = preferTerminals
                    ? (preferMatchingStock ? CMP_TERM_MATCH : CMP_TERM_NOMATCH)
                    : (preferMatchingStock ? CMP_NOTERM_MATCH : CMP_NOTERM_NOMATCH);
            sorted.sort(cmp);
            return sorted;
        }
        final int prefX = preferredPosOpt.getX();
        final int prefY = preferredPosOpt.getY();
        final int prefZ = preferredPosOpt.getZ();
        sorted.sort((a, b) -> {
            boolean aPref = a.x() == prefX && a.y() == prefY && a.z() == prefZ;
            boolean bPref = b.x() == prefX && b.y() == prefY && b.z() == prefZ;
            if (aPref != bPref) {
                return aPref ? -1 : 1;
            }
            return compareCandidatesNoPref(a, b, preferTerminals, preferMatchingStock);
        });
        return sorted;
    }

    /**
     * Pure-Java single-pass batch withdrawal planner across endpoint snapshots.
     * Ranks endpoints ONCE, iterates each endpoint ONCE across all remaining queries, and decrements
     * endpoint stock in-place so overlapping queries (e.g. {@code "ferro"} and
     * {@code "minecraft:iron_ingot"}) never double-allocate the same items.
     */
    public static List<BatchWithdrawAllocation> planBatchWithdrawFromSnapshots(
            List<StorageEndpointSnapshot> endpoints,
            Map<String, Integer> requestedByQuery,
            BlockPos preferredPosOpt
    ) {
        if (endpoints == null || endpoints.isEmpty()
                || requestedByQuery == null || requestedByQuery.isEmpty()) {
            return List.of();
        }
        List<BatchNeed> needs = new ArrayList<>(requestedByQuery.size());
        int totalRemaining = 0;
        for (Map.Entry<String, Integer> req : requestedByQuery.entrySet()) {
            if (req.getKey() == null || req.getKey().isBlank() || req.getValue() == null || req.getValue() <= 0) {
                continue;
            }
            int clamped = clamp(req.getValue(), 1, MAX_TRANSFER_COUNT);
            needs.add(new BatchNeed(req.getKey().trim(), clamped));
            totalRemaining += clamped;
        }
        if (needs.isEmpty()) {
            return List.of();
        }

        final boolean hasPref = preferredPosOpt != null;
        final int prefX = hasPref ? preferredPosOpt.getX() : 0;
        final int prefY = hasPref ? preferredPosOpt.getY() : 0;
        final int prefZ = hasPref ? preferredPosOpt.getZ() : 0;

        List<StorageEndpointSnapshot> ranked = new ArrayList<>(endpoints);
        ranked.sort((a, b) -> {
            if (hasPref) {
                boolean ap = a.x() == prefX && a.y() == prefY && a.z() == prefZ;
                boolean bp = b.x() == prefX && b.y() == prefY && b.z() == prefZ;
                if (ap != bp) {
                    return ap ? -1 : 1;
                }
            }
            int tierCmp = Integer.compare(
                    backendPriorityTier(a.backend(), a.isTerminal()),
                    backendPriorityTier(b.backend(), b.isTerminal()));
            if (tierCmp != 0) {
                return tierCmp;
            }
            int distCmp = Double.compare(a.distance(), b.distance());
            if (distCmp != 0) {
                return distCmp;
            }
            int xCmp = Integer.compare(a.x(), b.x());
            if (xCmp != 0) {
                return xCmp;
            }
            int yCmp = Integer.compare(a.y(), b.y());
            return yCmp != 0 ? yCmp : Integer.compare(a.z(), b.z());
        });

        List<BatchWithdrawAllocation> allocations = new ArrayList<>();
        for (StorageEndpointSnapshot ep : ranked) {
            if (totalRemaining <= 0) {
                break;
            }
            if (ep == null || ep.stock() == null || ep.stock().isEmpty()) {
                continue;
            }
            // Mutable live stock copy for this endpoint so overlapping queries cannot double-allocate
            Map<String, Integer> liveStock = new LinkedHashMap<>(ep.stock());
            for (BatchNeed need : needs) {
                if (need.remaining <= 0) {
                    continue;
                }
                int takenForQuery = 0;
                for (Map.Entry<String, Integer> itemEntry : liveStock.entrySet()) {
                    if (need.remaining <= 0) {
                        break;
                    }
                    int avail = itemEntry.getValue();
                    if (avail <= 0) {
                        continue;
                    }
                    if (!matchesStorageQuery(itemEntry.getKey(), "", null, need.query)) {
                        continue;
                    }
                    int take = Math.min(need.remaining, avail);
                    itemEntry.setValue(avail - take);
                    need.remaining -= take;
                    need.moved += take;
                    totalRemaining -= take;
                    takenForQuery += take;
                }
                if (takenForQuery > 0) {
                    allocations.add(new BatchWithdrawAllocation(
                            need.query, ep.x(), ep.y(), ep.z(), ep.backend(), takenForQuery));
                }
            }
        }
        return allocations;
    }

    /**
     * Pure-Java single-pass batch deposit planner across endpoint snapshots.
     * Routes each item to {@code preferredPosOpt}, then digital terminals (AE2 &gt; RS2 &gt; SSN),
     * then containers already holding that item, then nearest containers with free capacity.
     */
    public static List<BatchDepositAllocation> planBatchDepositToSnapshots(
            List<StorageEndpointSnapshot> endpoints,
            Map<String, Integer> itemsToDeposit,
            Map<Long, Integer> capacityByPosOpt,
            BlockPos preferredPosOpt
    ) {
        if (endpoints == null || endpoints.isEmpty()
                || itemsToDeposit == null || itemsToDeposit.isEmpty()) {
            return List.of();
        }
        Map<Long, Integer> remainingCap = new HashMap<>(endpoints.size() * 2);
        List<StorageEndpointSnapshot> openEndpoints = new ArrayList<>(endpoints.size());
        for (StorageEndpointSnapshot ep : endpoints) {
            if (ep == null || !ep.hasSpace()) {
                continue;
            }
            long posKey = BlockPos.asLong(ep.x(), ep.y(), ep.z());
            int cap = (capacityByPosOpt != null && capacityByPosOpt.containsKey(posKey))
                    ? Math.max(0, capacityByPosOpt.get(posKey))
                    : Integer.MAX_VALUE;
            if (cap <= 0) {
                continue;
            }
            remainingCap.put(posKey, cap);
            openEndpoints.add(ep);
        }
        if (openEndpoints.isEmpty()) {
            return List.of();
        }

        List<BatchDepositAllocation> plan = new ArrayList<>();
        for (Map.Entry<String, Integer> entry : itemsToDeposit.entrySet()) {
            String itemId = normalizeItemId(entry.getKey());
            int remaining = entry.getValue() == null ? 0 : Math.min(entry.getValue(), MAX_TRANSFER_COUNT);
            if (itemId.isEmpty() || remaining <= 0) {
                continue;
            }
            List<StorageCandidate> cands = new ArrayList<>(openEndpoints.size());
            Map<Long, StorageEndpointSnapshot> byPosKey = new HashMap<>(openEndpoints.size() * 2);
            for (StorageEndpointSnapshot ep : openEndpoints) {
                long pk = BlockPos.asLong(ep.x(), ep.y(), ep.z());
                int cap = remainingCap.getOrDefault(pk, 0);
                if (cap <= 0) {
                    continue;
                }
                boolean matchesStock = !ep.isTerminal() && ep.stock() != null && ep.stock().containsKey(itemId);
                cands.add(new StorageCandidate(
                        ep.x(), ep.y(), ep.z(), ep.backend(), ep.distance(),
                        ep.isTerminal(), matchesStock, true, cap));
                byPosKey.put(pk, ep);
            }
            List<StorageCandidate> ranked = rankStorageBackends(cands, true, true, preferredPosOpt);
            for (StorageCandidate cand : ranked) {
                if (remaining <= 0) {
                    break;
                }
                long pk = BlockPos.asLong(cand.x(), cand.y(), cand.z());
                int cap = remainingCap.getOrDefault(pk, 0);
                if (cap <= 0) {
                    continue;
                }
                int put = Math.min(remaining, cap);
                remainingCap.put(pk, cap == Integer.MAX_VALUE ? Integer.MAX_VALUE : cap - put);
                remaining -= put;
                plan.add(new BatchDepositAllocation(itemId, cand.x(), cand.y(), cand.z(), cand.backend(), put));
            }
        }
        return plan;
    }

    private static int backendPriorityTier(String backend, boolean isTerminal) {
        if (backend != null && !backend.isEmpty()) {
            switch (backend.charAt(0)) {
                case 'a' -> {
                    if (backend == BACKEND_AE2 || BACKEND_AE2.equals(backend)) {
                        return 0;
                    }
                }
                case 'r' -> {
                    if (backend == BACKEND_RS2 || BACKEND_RS2.equals(backend)) {
                        return 1;
                    }
                }
                case 's' -> {
                    if (backend == BACKEND_SSN || BACKEND_SSN.equals(backend)) {
                        return 2;
                    }
                    if (backend == BACKEND_SOPHISTICATED_STORAGE || BACKEND_SOPHISTICATED_STORAGE.equals(backend)) {
                        return 4;
                    }
                    if (backend == BACKEND_STORAGE_DRAWERS || BACKEND_STORAGE_DRAWERS.equals(backend)) {
                        return 5;
                    }
                }
                case 'd' -> {
                    if (backend == BACKEND_DOUBLE_CHEST || BACKEND_DOUBLE_CHEST.equals(backend)) {
                        return 4;
                    }
                }
                case 'n' -> {
                    if (backend == BACKEND_NEOFORGE_CAPABILITY || BACKEND_NEOFORGE_CAPABILITY.equals(backend)) {
                        return 4;
                    }
                }
                default -> {
                }
            }
        }
        return isTerminal ? 3 : 6;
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
    // Spatial Cache Public Invalidation & Diagnostics API
    // =========================================================================

    /**
     * Invalidates any cached spatial chest/terminal region in {@code level} covering (or adjacent
     * to, for double-chest pairing) {@code changedPos}.
     */
    public static void invalidateSpatialCache(ServerLevel level, BlockPos changedPos) {
        if (level == null || changedPos == null) {
            return;
        }
        SPATIAL_CACHE.invalidateBlock(dimensionKey(level), changedPos.getX(), changedPos.getY(), changedPos.getZ());
    }

    /**
     * Dimension-keyed block-change invalidation hook (usable from events or pure-Java tests).
     */
    public static void invalidateSpatialCache(String dimensionKey, int x, int y, int z) {
        if (dimensionKey == null || dimensionKey.isEmpty()) {
            return;
        }
        SPATIAL_CACHE.invalidateBlock(dimensionKey, x, y, z);
    }

    /**
     * Invalidates any cached spatial region overlapping the unloaded chunk {@code (chunkX, chunkZ)}.
     */
    public static void invalidateSpatialCacheForChunk(ServerLevel level, int chunkX, int chunkZ) {
        if (level == null) {
            return;
        }
        SPATIAL_CACHE.invalidateChunk(dimensionKey(level), chunkX, chunkZ);
    }

    /**
     * Invalidates all cached spatial regions for {@code level} (e.g. on {@link LevelEvent.Unload}).
     */
    public static void invalidateSpatialCacheForDimension(ServerLevel level) {
        if (level == null) {
            return;
        }
        SPATIAL_CACHE.invalidateDimension(dimensionKey(level));
    }

    /**
     * Clears all cached spatial regions.
     */
    public static void clearSpatialCache() {
        SPATIAL_CACHE.clear();
    }

    /**
     * Returns the current number of cached spatial regions.
     */
    public static int spatialCacheSize() {
        return SPATIAL_CACHE.size();
    }

    private static String dimensionKey(ServerLevel level) {
        return level.dimension().identifier().toString();
    }

    private static void ensureSpatialCacheEventHooks() {
        if (EVENT_HOOKS_REGISTERED.get() || !EVENT_HOOKS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        try {
            NeoForge.EVENT_BUS.addListener(BreakBlockEvent.class, event -> {
                LevelAccessor acc = event.getLevel();
                if (acc instanceof ServerLevel sl && SPATIAL_CACHE.size() > 0) {
                    invalidateSpatialCache(sl, event.getPos());
                }
            });
            NeoForge.EVENT_BUS.addListener(BlockEvent.EntityPlaceEvent.class, event -> {
                LevelAccessor acc = event.getLevel();
                if (acc instanceof ServerLevel sl && SPATIAL_CACHE.size() > 0) {
                    invalidateSpatialCache(sl, event.getPos());
                }
            });
            NeoForge.EVENT_BUS.addListener(BlockEvent.NeighborNotifyEvent.class, event -> {
                LevelAccessor acc = event.getLevel();
                if (acc instanceof ServerLevel sl && SPATIAL_CACHE.size() > 0) {
                    String dim = dimensionKey(sl);
                    BlockPos pos = event.getPos();
                    BlockState state = event.getState();
                    if ((state != null && state.hasBlockEntity())
                            || SPATIAL_CACHE.hasEndpointNear(dim, pos.getX(), pos.getY(), pos.getZ())) {
                        SPATIAL_CACHE.invalidateBlock(dim, pos.getX(), pos.getY(), pos.getZ());
                    }
                }
            });
            NeoForge.EVENT_BUS.addListener(ChunkEvent.Unload.class, event -> {
                LevelAccessor acc = event.getLevel();
                if (acc instanceof ServerLevel sl && SPATIAL_CACHE.size() > 0 && event.getChunk() != null) {
                    ChunkPos cp = event.getChunk().getPos();
                    invalidateSpatialCacheForChunk(sl, cp.x(), cp.z());
                }
            });
            NeoForge.EVENT_BUS.addListener(LevelEvent.Unload.class, event -> {
                LevelAccessor acc = event.getLevel();
                if (acc instanceof ServerLevel sl) {
                    invalidateSpatialCacheForDimension(sl);
                }
            });
        } catch (Throwable t) {
            LOG.debug("[oalgomind] Skipping spatial cache NeoForge event hook registration: {}", t.toString());
        }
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
     * usable as a 3x3 crafting table equivalent. Backed by the short-TTL spatial cache and chunk
     * BlockEntity index (zero 60k-block triple-loop).
     */
    public static boolean hasNearbyCraftingTerminal(ServerLevel level, BlockPos center, int radius) {
        if (level == null || center == null) {
            return false;
        }
        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        List<CachedStorageBlock> blocks = getOrScanCachedBlocks(level, center, r);
        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int ySpan = Math.min(r, MAX_Y_SPAN);
        int minY = Math.max(level.getMinY(), cy - ySpan);
        int maxY = Math.min(level.getMaxY() - 1, cy + ySpan);

        for (int i = 0, n = blocks.size(); i < n; i++) {
            CachedStorageBlock blk = blocks.get(i);
            if (!blk.isCraftingTerminal()) {
                continue;
            }
            BlockPos p = blk.pos();
            if (Math.abs(p.getX() - cx) <= r && Math.abs(p.getZ() - cz) <= r
                    && p.getY() >= minY && p.getY() <= maxY) {
                return true;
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
        StorageAdapter adapter = resolveAdapterAt(level, pos, null, null);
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
        StorageAdapter adapter = resolveAdapterAt(level, pos, null, null);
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
        Map<Long, DiscoveredEndpoint> byPosKey = new HashMap<>(endpoints.size() * 2);
        List<StorageCandidate> candidates = new ArrayList<>();

        // If preferredPosOpt is set, check it first so we can early-exit if preferredPos alone satisfies requested
        int accumulated = 0;
        int lastCoveredTier = -1;
        double lastCoveredDist = -1.0;

        if (preferredPosOpt != null) {
            for (DiscoveredEndpoint ep : endpoints) {
                if (ep.pos().equals(preferredPosOpt)) {
                    int avail = ep.adapter().countMatching(filter);
                    if (avail > 0) {
                        byPosKey.put(ep.pos().asLong(), ep);
                        candidates.add(new StorageCandidate(
                                ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                                ep.backend(), ep.distance(), ep.isTerminal(),
                                true, true, avail
                        ));
                        accumulated = safeAdd(accumulated, avail);
                    }
                    break;
                }
            }
        }

        // Endpoints are already sorted by (backendPriorityTier, distance). Once strictly higher-priority
        // endpoints already cover requested count, skip counting lower-priority/farther containers.
        if (accumulated < requested) {
            for (DiscoveredEndpoint ep : endpoints) {
                if (preferredPosOpt != null && ep.pos().equals(preferredPosOpt)) {
                    continue;
                }
                int tier = backendPriorityTier(ep.backend(), ep.isTerminal());
                if (accumulated >= requested && (tier > lastCoveredTier || ep.distance() > lastCoveredDist)) {
                    break;
                }
                int avail = ep.adapter().countMatching(filter);
                if (avail <= 0) {
                    continue;
                }
                byPosKey.put(ep.pos().asLong(), ep);
                candidates.add(new StorageCandidate(
                        ep.pos().getX(), ep.pos().getY(), ep.pos().getZ(),
                        ep.backend(), ep.distance(), ep.isTerminal(),
                        true, true, avail
                ));
                accumulated = safeAdd(accumulated, avail);
                lastCoveredTier = tier;
                lastCoveredDist = ep.distance();
            }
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
            DiscoveredEndpoint ep = byPosKey.get(BlockPos.asLong(alloc.x(), alloc.y(), alloc.z()));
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
     * Single-pass batch multi-item withdrawal from nearby storage into companion inventory.
     * Discovers nearby chests/terminals ONCE and scans each endpoint ONCE across all requested
     * queries (eliminating per-ingredient radius scans and redundant container/ME scans).
     */
    public static JsonObject withdrawBatchFromNearbyStorage(
            OalgoCompanionEntity companion,
            Map<String, Integer> requestedByQuery,
            int radius,
            BlockPos preferredPosOpt
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        if (requestedByQuery == null || requestedByQuery.isEmpty()) {
            JsonObject empty = JsonUtil.ok();
            empty.addProperty("ok", false);
            empty.addProperty("moved", 0);
            empty.addProperty("requested", 0);
            empty.addProperty("remaining", 0);
            empty.addProperty("fullySatisfied", true);
            empty.add("byQuery", new JsonObject());
            empty.add("items", new JsonObject());
            empty.add("sources", new JsonArray());
            return empty;
        }

        List<BatchNeed> needs = new ArrayList<>(requestedByQuery.size());
        int totalRequested = 0;
        for (Map.Entry<String, Integer> req : requestedByQuery.entrySet()) {
            if (req.getKey() == null || req.getKey().isBlank() || req.getValue() == null || req.getValue() <= 0) {
                continue;
            }
            int clamped = clamp(req.getValue(), 1, MAX_TRANSFER_COUNT);
            needs.add(new BatchNeed(req.getKey().trim(), clamped));
            totalRequested += clamped;
        }
        if (needs.isEmpty()) {
            JsonObject empty = JsonUtil.ok();
            empty.addProperty("ok", false);
            empty.addProperty("moved", 0);
            empty.addProperty("requested", 0);
            empty.addProperty("remaining", 0);
            empty.addProperty("fullySatisfied", true);
            empty.add("byQuery", new JsonObject());
            empty.add("items", new JsonObject());
            empty.add("sources", new JsonArray());
            return empty;
        }

        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        if (preferredPosOpt != null && endpoints.size() > 1) {
            endpoints = new ArrayList<>(endpoints);
            endpoints.sort((a, b) -> {
                boolean ap = a.pos().equals(preferredPosOpt);
                boolean bp = b.pos().equals(preferredPosOpt);
                if (ap != bp) {
                    return ap ? -1 : 1;
                }
                int t = Integer.compare(
                        backendPriorityTier(a.backend(), a.isTerminal()),
                        backendPriorityTier(b.backend(), b.isTerminal()));
                return t != 0 ? t : Double.compare(a.distance(), b.distance());
            });
        }

        CompanionInventory inv = companion.getInventory();
        Map<String, Integer> movedByItem = new LinkedHashMap<>();
        JsonArray sourcesArr = new JsonArray();
        int totalMoved = 0;
        int totalRemaining = totalRequested;

        for (DiscoveredEndpoint ep : endpoints) {
            if (totalRemaining <= 0) {
                break;
            }
            int movedHere = ep.adapter().withdrawBatch(inv, needs, movedByItem);
            if (movedHere > 0) {
                totalMoved += movedHere;
                totalRemaining = Math.max(0, totalRemaining - movedHere);
                JsonObject so = new JsonObject();
                so.addProperty("x", ep.pos().getX());
                so.addProperty("y", ep.pos().getY());
                so.addProperty("z", ep.pos().getZ());
                so.addProperty("backend", ep.backend());
                so.addProperty("moved", movedHere);
                sourcesArr.add(so);
            }
        }

        if (totalMoved > 0) {
            companion.syncEquipmentFromInventory();
        }

        JsonObject byQueryObj = new JsonObject();
        for (BatchNeed need : needs) {
            JsonObject qObj = new JsonObject();
            qObj.addProperty("requested", need.requested);
            qObj.addProperty("moved", need.moved);
            qObj.addProperty("remaining", need.remaining);
            byQueryObj.add(need.query, qObj);
        }

        JsonObject itemsObj = new JsonObject();
        for (Map.Entry<String, Integer> e : movedByItem.entrySet()) {
            itemsObj.addProperty(e.getKey(), e.getValue());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("ok", totalMoved > 0);
        out.addProperty("moved", totalMoved);
        out.addProperty("requested", totalRequested);
        out.addProperty("remaining", totalRemaining);
        out.addProperty("fullySatisfied", totalRemaining == 0);
        out.add("byQuery", byQueryObj);
        out.add("items", itemsObj);
        out.add("sources", sourcesArr);
        if (totalMoved == 0) {
            out.addProperty("message", "No matching batch items found in nearby storage (radius " + r + ")");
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
        Map<Long, DiscoveredEndpoint> byPosKey = new HashMap<>(endpoints.size() * 2);
        List<StorageCandidate> candidates = new ArrayList<>(endpoints.size());
        for (DiscoveredEndpoint ep : endpoints) {
            boolean hasSpace = ep.isTerminal() || ep.adapter().hasSpaceHint();
            if (!hasSpace) {
                continue;
            }
            boolean hasMatch = !ep.isTerminal() && ep.adapter().containsAnyItemId(itemsToDeposit);
            byPosKey.put(ep.pos().asLong(), ep);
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
            DiscoveredEndpoint ep = byPosKey.get(BlockPos.asLong(cand.x(), cand.y(), cand.z()));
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
     * Single-pass batch multi-filter deposit from companion inventory into nearby storage.
     * Scans nearby storage ONCE and routes all items matching any filter in {@code filters}
     * (preserving offhand protection unless an explicit non-wildcard filter matches offhand).
     */
    public static JsonObject depositBatchToNearbyStorage(
            OalgoCompanionEntity companion,
            Collection<String> filters,
            int radius,
            BlockPos preferredPosOpt
    ) {
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        if (filters == null || filters.isEmpty()) {
            return depositToNearbyStorage(companion, "", radius, preferredPosOpt);
        }
        List<String> normalizedFilters = new ArrayList<>(filters.size());
        for (String f : filters) {
            if (f != null) {
                normalizedFilters.add(f.trim());
            }
        }
        if (normalizedFilters.isEmpty()) {
            return depositToNearbyStorage(companion, "", radius, preferredPosOpt);
        }
        if (normalizedFilters.size() == 1) {
            return depositToNearbyStorage(companion, normalizedFilters.get(0), radius, preferredPosOpt);
        }

        int r = clamp(radius <= 0 ? DEFAULT_RADIUS : radius, MIN_RADIUS, MAX_RADIUS);
        CompanionInventory inv = companion.getInventory();
        Set<String> itemsToDeposit = new HashSet<>();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesAnyStackQuery(st, normalizedFilters)) {
                String id = itemIdOf(st);
                if (!id.isEmpty()) {
                    itemsToDeposit.add(id);
                }
            }
        }
        ItemStack offhand = inv.getOffHand();
        if (shouldDepositOffhandAny(normalizedFilters, offhand)) {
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
            out.add("items", new JsonObject());
            out.addProperty("message", "No matching items in companion inventory to deposit");
            return out;
        }

        List<DiscoveredEndpoint> endpoints = discoverNearbyEndpoints(level, companion.blockPosition(), r);
        Map<Long, DiscoveredEndpoint> byPosKey = new HashMap<>(endpoints.size() * 2);
        List<StorageCandidate> candidates = new ArrayList<>(endpoints.size());
        for (DiscoveredEndpoint ep : endpoints) {
            boolean hasSpace = ep.isTerminal() || ep.adapter().hasSpaceHint();
            if (!hasSpace) {
                continue;
            }
            boolean hasMatch = !ep.isTerminal() && ep.adapter().containsAnyItemId(itemsToDeposit);
            byPosKey.put(ep.pos().asLong(), ep);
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
            DiscoveredEndpoint ep = byPosKey.get(BlockPos.asLong(cand.x(), cand.y(), cand.z()));
            if (ep == null) {
                continue;
            }
            Map<String, Integer> movedHere = new LinkedHashMap<>();
            int moved = ep.adapter().depositBatch(inv, normalizedFilters, movedHere);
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
            if (!hasAnyMatchingAnyInInventory(inv, normalizedFilters)) {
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
            out.addProperty("message", "No nearby storage accepted the batch items (radius " + r + ")");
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
    // Spatial Discovery, Short-TTL Cache & Deduplication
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

    private record CachedStorageBlock(
            BlockPos pos,
            BlockState expectedState,
            String blockId,
            boolean isCraftingTerminal,
            Direction preferredCapDir
    ) {
    }

    private static final class BatchNeed {
        final String query;
        final int requested;
        int remaining;
        int moved;

        BatchNeed(String query, int requested) {
            this.query = query;
            this.requested = requested;
            this.remaining = requested;
            this.moved = 0;
        }
    }

    private static final class DedupeContext {
        final Set<Long> visitedDoubleChests = new HashSet<>();
        final Set<Object> visitedAe2Grids = Collections.newSetFromMap(new IdentityHashMap<>());
        final Set<Object> visitedRs2Networks = Collections.newSetFromMap(new IdentityHashMap<>());
        final Set<BlockPos> visitedSsnMasters = new HashSet<>();
    }

    /**
     * Thread-safe, bounded, pure-Java short-TTL spatial region cache with containing-region hits
     * and clean block/chunk/dimension invalidation. Package-private for direct unit testing.
     */
    static final class SpatialEndpointCache<T> {
        static final class RegionEntry<T> {
            final String dimKey;
            final int centerX;
            final int centerY;
            final int centerZ;
            final int radius;
            final int ySpan;
            final long createdTick;
            final long createdAtMs;
            final List<T> entries;
            final long[] posKeys;

            RegionEntry(
                    String dimKey, int centerX, int centerY, int centerZ,
                    int radius, int ySpan, long createdTick, long createdAtMs,
                    List<T> entries, long[] posKeys
            ) {
                this.dimKey = dimKey;
                this.centerX = centerX;
                this.centerY = centerY;
                this.centerZ = centerZ;
                this.radius = radius;
                this.ySpan = ySpan;
                this.createdTick = createdTick;
                this.createdAtMs = createdAtMs;
                this.entries = entries;
                this.posKeys = posKeys;
            }

            boolean isExpired(long nowTick, long nowMs, long ttlTicks, long ttlMs) {
                if (nowTick < createdTick || (nowTick - createdTick) >= ttlTicks) {
                    return true;
                }
                return ttlMs > 0L && nowMs >= createdAtMs && (nowMs - createdAtMs) >= ttlMs;
            }

            boolean covers(int qx, int qy, int qz, int qr, int qYSpan) {
                return Math.abs(qx - centerX) + qr <= radius
                        && Math.abs(qz - centerZ) + qr <= radius
                        && Math.abs(qy - centerY) + qYSpan <= ySpan;
            }

            boolean affectedByBlock(int bx, int by, int bz) {
                // +1 margin catches adjacent double-chest half placement/removal on boundary
                return Math.abs(bx - centerX) <= radius + 1
                        && Math.abs(bz - centerZ) <= radius + 1
                        && Math.abs(by - centerY) <= ySpan + 1;
            }

            boolean overlapsChunk(int chunkX, int chunkZ) {
                int minX = chunkX << 4;
                int maxX = minX + 15;
                int minZ = chunkZ << 4;
                int maxZ = minZ + 15;
                return (centerX - radius - 1) <= maxX && minX <= (centerX + radius + 1)
                        && (centerZ - radius - 1) <= maxZ && minZ <= (centerZ + radius + 1);
            }

            boolean hasEndpointNear(int bx, int by, int bz) {
                for (long pk : posKeys) {
                    int ex = BlockPos.getX(pk);
                    int ey = BlockPos.getY(pk);
                    int ez = BlockPos.getZ(pk);
                    if (Math.abs(ex - bx) <= 1 && Math.abs(ey - by) <= 1 && Math.abs(ez - bz) <= 1) {
                        return true;
                    }
                }
                return false;
            }
        }

        private final long ttlTicks;
        private final long ttlMs;
        private final int maxEntries;
        private final List<RegionEntry<T>> regions = new ArrayList<>();
        private long hits;
        private long misses;
        private long invalidations;

        SpatialEndpointCache(long ttlTicks, long ttlMs, int maxEntries) {
            this.ttlTicks = Math.max(1L, ttlTicks);
            this.ttlMs = Math.max(0L, ttlMs);
            this.maxEntries = Math.max(1, maxEntries);
        }

        synchronized RegionEntry<T> lookup(
                String dimKey, int cx, int cy, int cz, int radius, int ySpan, long nowTick, long nowMs
        ) {
            for (int i = regions.size() - 1; i >= 0; i--) {
                RegionEntry<T> reg = regions.get(i);
                if (reg.isExpired(nowTick, nowMs, ttlTicks, ttlMs)) {
                    regions.remove(i);
                    continue;
                }
                if (reg.dimKey.equals(dimKey) && reg.covers(cx, cy, cz, radius, ySpan)) {
                    hits++;
                    return reg;
                }
            }
            misses++;
            return null;
        }

        synchronized void put(
                String dimKey, int cx, int cy, int cz, int radius, int ySpan,
                long nowTick, long nowMs, List<T> entries, long[] posKeys
        ) {
            // Evict expired entries and any older region strictly superseded by this new region
            for (int i = regions.size() - 1; i >= 0; i--) {
                RegionEntry<T> reg = regions.get(i);
                if (reg.isExpired(nowTick, nowMs, ttlTicks, ttlMs)
                        || (reg.dimKey.equals(dimKey)
                        && Math.abs(reg.centerX - cx) + reg.radius <= radius
                        && Math.abs(reg.centerZ - cz) + reg.radius <= radius
                        && Math.abs(reg.centerY - cy) + reg.ySpan <= ySpan)) {
                    regions.remove(i);
                }
            }
            while (regions.size() >= maxEntries) {
                regions.remove(0);
            }
            regions.add(new RegionEntry<>(
                    dimKey, cx, cy, cz, radius, ySpan, nowTick, nowMs,
                    List.copyOf(entries), posKeys));
        }

        synchronized void removeRegion(RegionEntry<T> target) {
            if (regions.remove(target)) {
                invalidations++;
            }
        }

        synchronized boolean hasEndpointNear(String dimKey, int bx, int by, int bz) {
            for (int i = 0, n = regions.size(); i < n; i++) {
                RegionEntry<T> reg = regions.get(i);
                if (reg.dimKey.equals(dimKey) && reg.affectedByBlock(bx, by, bz)
                        && reg.hasEndpointNear(bx, by, bz)) {
                    return true;
                }
            }
            return false;
        }

        synchronized int invalidateBlock(String dimKey, int bx, int by, int bz) {
            int removed = 0;
            for (int i = regions.size() - 1; i >= 0; i--) {
                RegionEntry<T> reg = regions.get(i);
                if (reg.dimKey.equals(dimKey) && reg.affectedByBlock(bx, by, bz)) {
                    regions.remove(i);
                    removed++;
                }
            }
            invalidations += removed;
            return removed;
        }

        synchronized int invalidateChunk(String dimKey, int chunkX, int chunkZ) {
            int removed = 0;
            for (int i = regions.size() - 1; i >= 0; i--) {
                RegionEntry<T> reg = regions.get(i);
                if (reg.dimKey.equals(dimKey) && reg.overlapsChunk(chunkX, chunkZ)) {
                    regions.remove(i);
                    removed++;
                }
            }
            invalidations += removed;
            return removed;
        }

        synchronized int invalidateDimension(String dimKey) {
            int removed = 0;
            for (int i = regions.size() - 1; i >= 0; i--) {
                if (regions.get(i).dimKey.equals(dimKey)) {
                    regions.remove(i);
                    removed++;
                }
            }
            invalidations += removed;
            return removed;
        }

        synchronized void clear() {
            regions.clear();
        }

        synchronized int size() {
            return regions.size();
        }

        synchronized long hits() {
            return hits;
        }

        synchronized long misses() {
            return misses;
        }

        synchronized long invalidations() {
            return invalidations;
        }
    }

    private static List<CachedStorageBlock> getOrScanCachedBlocks(
            ServerLevel level,
            BlockPos center,
            int radius
    ) {
        ensureSpatialCacheEventHooks();
        String dimKey = dimensionKey(level);
        long nowTick = level.getGameTime();
        long nowMs = System.currentTimeMillis();
        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int ySpan = Math.min(radius, MAX_Y_SPAN);

        SpatialEndpointCache.RegionEntry<CachedStorageBlock> hit =
                SPATIAL_CACHE.lookup(dimKey, cx, cy, cz, radius, ySpan, nowTick, nowMs);
        if (hit != null) {
            // Lightweight per-hit liveness check: verify each cached endpoint in bounds is still loaded
            // with the exact same immutable BlockState and non-removed BlockEntity.
            boolean allLive = true;
            List<CachedStorageBlock> cached = hit.entries;
            for (int i = 0, n = cached.size(); i < n; i++) {
                CachedStorageBlock blk = cached.get(i);
                BlockPos pos = blk.pos();
                if (Math.abs(pos.getX() - cx) > radius || Math.abs(pos.getZ() - cz) > radius
                        || Math.abs(pos.getY() - cy) > ySpan) {
                    continue;
                }
                if (!level.isLoaded(pos) || level.getBlockState(pos) != blk.expectedState()) {
                    allLive = false;
                    break;
                }
                BlockEntity be = level.getBlockEntity(pos);
                if (be == null || be.isRemoved()) {
                    allLive = false;
                    break;
                }
            }
            if (allLive) {
                return cached;
            }
            SPATIAL_CACHE.removeRegion(hit);
        }

        // Cold scan: enumerate loaded chunks' BlockEntity maps (16 chunks instead of 60,025 blocks!)
        // with a small overscan (+2) so short companion movements still hit the cache.
        int scanR = Math.min(MAX_RADIUS, radius + SPATIAL_CACHE_OVERSCAN);
        int scanYSpan = Math.min(scanR, MAX_Y_SPAN);
        int minY = Math.max(level.getMinY(), cy - scanYSpan);
        int maxY = Math.min(level.getMaxY() - 1, cy + scanYSpan);

        int minChunkX = (cx - scanR) >> 4;
        int maxChunkX = (cx + scanR) >> 4;
        int minChunkZ = (cz - scanR) >> 4;
        int maxChunkZ = (cz + scanR) >> 4;

        List<CachedStorageBlock> found = new ArrayList<>();
        Direction[] capDirOut = new Direction[1];

        for (int chunkX = minChunkX; chunkX <= maxChunkX; chunkX++) {
            for (int chunkZ = minChunkZ; chunkZ <= maxChunkZ; chunkZ++) {
                LevelChunk chunk = level.getChunkSource().getChunkNow(chunkX, chunkZ);
                if (chunk == null) {
                    continue;
                }
                Map<BlockPos, BlockEntity> blockEntities = chunk.getBlockEntities();
                if (blockEntities.isEmpty()) {
                    continue;
                }
                for (Map.Entry<BlockPos, BlockEntity> entry : blockEntities.entrySet()) {
                    BlockEntity be = entry.getValue();
                    if (be == null || be.isRemoved()) {
                        continue;
                    }
                    BlockPos pos = entry.getKey();
                    int px = pos.getX();
                    int py = pos.getY();
                    int pz = pos.getZ();
                    if (py < minY || py > maxY || Math.abs(px - cx) > scanR || Math.abs(pz - cz) > scanR) {
                        continue;
                    }
                    BlockState state = chunk.getBlockState(pos);
                    if (state.isAir() || !state.hasBlockEntity()) {
                        continue;
                    }
                    Identifier bid = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                    String blockId = bid != null ? bid.toString() : "unknown";
                    boolean isCraftingTerm = isCraftingTerminalBlock(blockId, be);

                    capDirOut[0] = null;
                    boolean hasStorage = isStorageBlockEntity(level, pos, state, be, blockId, capDirOut);
                    if (hasStorage || isCraftingTerm) {
                        found.add(new CachedStorageBlock(
                                pos.immutable(), state, blockId, isCraftingTerm, capDirOut[0]));
                    }
                }
            }
        }

        long[] posKeys = new long[found.size()];
        for (int i = 0; i < found.size(); i++) {
            posKeys[i] = found.get(i).pos().asLong();
        }
        SPATIAL_CACHE.put(dimKey, cx, cy, cz, scanR, scanYSpan, nowTick, nowMs, found, posKeys);
        return found;
    }

    private static boolean isCraftingTerminalBlock(String blockId, BlockEntity be) {
        if (containsLower(blockId, 0, blockId.length(), "crafting_grid")
                || containsLower(blockId, 0, blockId.length(), "crafting_terminal")
                || containsLower(blockId, 0, blockId.length(), "storagenetwork:request")) {
            return true;
        }
        return Ae2ReflectBackend.hasCraftingTerminalPart(be);
    }

    /**
     * Pure-Java zero-allocation guard rejecting non-storage functional, farming, processing,
     * automation, display, and trash blocks (including Botany Pots / Botany Pots Tiers, furnaces,
     * sifters, pipes, chutes, depots, deployers, smelters, generators, and trash cans) from being
     * treated as general storage chests.
     */
    public static boolean isProtectedNonStorageBlockId(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return false;
        }
        int start = trimStart(blockId);
        int end = trimEnd(blockId, start);
        if (start >= end) {
            return false;
        }
        int colon = blockId.indexOf(':', start);
        int nsStart = start;
        int nsEnd = (colon >= start && colon < end) ? colon : start;
        int pStart = (colon >= start && colon < end) ? (colon + 1) : start;
        int pEnd = end;
        if (pStart >= pEnd) {
            return false;
        }

        // 1. Hard-blocked namespaces whose block entities are functional devices/farms/pipes/trash,
        //    never general player storage chests (checked before any storage-keyword allowlist so
        //    e.g. botanypotstiers:*_hopper_botany_pot is always protected).
        if (nsEnd > nsStart) {
            if (equalsLower(blockId, nsStart, nsEnd, "botanypots")
                    || equalsLower(blockId, nsStart, nsEnd, "botanypotstiers")
                    || equalsLower(blockId, nsStart, nsEnd, "botanytrees")
                    || equalsLower(blockId, nsStart, nsEnd, "pipez")
                    || equalsLower(blockId, nsStart, nsEnd, "laserio")
                    || equalsLower(blockId, nsStart, nsEnd, "xnet")
                    || equalsLower(blockId, nsStart, nsEnd, "prettypipes")
                    || equalsLower(blockId, nsStart, nsEnd, "createsifter")
                    || equalsLower(blockId, nsStart, nsEnd, "ironfurnaces")
                    || equalsLower(blockId, nsStart, nsEnd, "waystones")
                    || equalsLower(blockId, nsStart, nsEnd, "productivebees")
                    || equalsLower(blockId, nsStart, nsEnd, "mysticalagriculture")
                    || equalsLower(blockId, nsStart, nsEnd, "trashcans")) {
                return true;
            }
        }

        // 2. Always protect any botany_pot / trash_can regardless of mod namespace.
        if (containsLower(blockId, pStart, pEnd, "botany_pot")
                || containsLower(blockId, pStart, pEnd, "trash_can")
                || containsLower(blockId, pStart, pEnd, "trashcan")) {
            return true;
        }

        // 3. Explicit genuine storage containers are never rejected by machine/workstation keywords.
        if (hasPathToken(blockId, pStart, pEnd, "chest")
                || hasPathToken(blockId, pStart, pEnd, "barrel")
                || hasPathToken(blockId, pStart, pEnd, "shulker")
                || containsLower(blockId, pStart, pEnd, "item_vault")
                || hasPathToken(blockId, pStart, pEnd, "crate")
                || hasPathToken(blockId, pStart, pEnd, "drawer")
                || hasPathToken(blockId, pStart, pEnd, "drawers")
                || hasPathToken(blockId, pStart, pEnd, "cabinet")
                || hasPathToken(blockId, pStart, pEnd, "fridge")
                || hasPathToken(blockId, pStart, pEnd, "pantry")
                || hasPathToken(blockId, pStart, pEnd, "strongbox")
                || hasPathToken(blockId, pStart, pEnd, "toolbox")
                || hasPathToken(blockId, pStart, pEnd, "repository")
                || containsLower(blockId, pStart, pEnd, "storage_lectern")
                || hasPathToken(blockId, pStart, pEnd, "backpack")
                || hasPathToken(blockId, pStart, pEnd, "bin")
                || hasPathToken(blockId, pStart, pEnd, "silo")) {
            return false;
        }

        // 4. Non-storage functional, farming, cooking, processing, automation, and display blocks.
        return hasPathToken(blockId, pStart, pEnd, "furnace")
                || hasPathToken(blockId, pStart, pEnd, "smoker")
                || hasPathToken(blockId, pStart, pEnd, "smelter")
                || hasPathToken(blockId, pStart, pEnd, "foundry")
                || hasPathToken(blockId, pStart, pEnd, "kiln")
                || hasPathToken(blockId, pStart, pEnd, "oven")
                || containsLower(blockId, pStart, pEnd, "brewing_stand")
                || containsLower(blockId, pStart, pEnd, "cooking_pot")
                || containsLower(blockId, pStart, pEnd, "cutting_board")
                || hasPathToken(blockId, pStart, pEnd, "skillet")
                || hasPathToken(blockId, pStart, pEnd, "stove")
                || hasPathToken(blockId, pStart, pEnd, "campfire")
                || hasPathToken(blockId, pStart, pEnd, "jukebox")
                || containsLower(blockId, pStart, pEnd, "chiseled_bookshelf")
                || hasPathToken(blockId, pStart, pEnd, "lectern")
                || containsLower(blockId, pStart, pEnd, "decorated_pot")
                || containsLower(blockId, pStart, pEnd, "flower_pot")
                || hasPathToken(blockId, pStart, pEnd, "planter")
                || hasPathToken(blockId, pStart, pEnd, "cloche")
                || hasPathToken(blockId, pStart, pEnd, "phytogenic")
                || hasPathToken(blockId, pStart, pEnd, "beehive")
                || containsLower(blockId, pStart, pEnd, "bee_nest")
                || hasPathToken(blockId, pStart, pEnd, "centrifuge")
                || hasPathToken(blockId, pStart, pEnd, "incubator")
                || hasPathToken(blockId, pStart, pEnd, "crafter")
                || hasPathToken(blockId, pStart, pEnd, "beacon")
                || hasPathToken(blockId, pStart, pEnd, "composter")
                || containsLower(blockId, pStart, pEnd, "respawn_anchor")
                || containsLower(blockId, pStart, pEnd, "suspicious_sand")
                || containsLower(blockId, pStart, pEnd, "suspicious_gravel")
                || hasPathToken(blockId, pStart, pEnd, "brushable")
                || hasPathToken(blockId, pStart, pEnd, "dispenser")
                || hasPathToken(blockId, pStart, pEnd, "dropper")
                || hasPathToken(blockId, pStart, pEnd, "hopper")
                || hasPathToken(blockId, pStart, pEnd, "chute")
                || hasPathToken(blockId, pStart, pEnd, "funnel")
                || hasPathToken(blockId, pStart, pEnd, "depot")
                || hasPathToken(blockId, pStart, pEnd, "basin")
                || hasPathToken(blockId, pStart, pEnd, "deployer")
                || hasPathToken(blockId, pStart, pEnd, "belt")
                || hasPathToken(blockId, pStart, pEnd, "millstone")
                || hasPathToken(blockId, pStart, pEnd, "crusher")
                || containsLower(blockId, pStart, pEnd, "crushing_wheel")
                || hasPathToken(blockId, pStart, pEnd, "pulverizer")
                || hasPathToken(blockId, pStart, pEnd, "macerator")
                || hasPathToken(blockId, pStart, pEnd, "compressor")
                || hasPathToken(blockId, pStart, pEnd, "combiner")
                || hasPathToken(blockId, pStart, pEnd, "extruder")
                || hasPathToken(blockId, pStart, pEnd, "sifter")
                || hasPathToken(blockId, pStart, pEnd, "sawmill")
                || hasPathToken(blockId, pStart, pEnd, "assembler")
                || hasPathToken(blockId, pStart, pEnd, "inscriber")
                || hasPathToken(blockId, pStart, pEnd, "charger")
                || containsLower(blockId, pStart, pEnd, "enrichment_chamber")
                || containsLower(blockId, pStart, pEnd, "metallurgic_infuser")
                || containsLower(blockId, pStart, pEnd, "purification_chamber")
                || containsLower(blockId, pStart, pEnd, "mechanical_press")
                || containsLower(blockId, pStart, pEnd, "mechanical_mixer")
                || containsLower(blockId, pStart, pEnd, "mechanical_saw")
                || hasPathToken(blockId, pStart, pEnd, "compactor")
                || hasPathToken(blockId, pStart, pEnd, "electrolyzer")
                || hasPathToken(blockId, pStart, pEnd, "separator")
                || hasPathToken(blockId, pStart, pEnd, "distiller")
                || hasPathToken(blockId, pStart, pEnd, "reactor")
                || hasPathToken(blockId, pStart, pEnd, "generator")
                || hasPathToken(blockId, pStart, pEnd, "dynamo")
                || hasPathToken(blockId, pStart, pEnd, "turbine")
                || hasPathToken(blockId, pStart, pEnd, "capacitor")
                || containsLower(blockId, pStart, pEnd, "sag_mill")
                || containsLower(blockId, pStart, pEnd, "slice_and_splice")
                || containsLower(blockId, pStart, pEnd, "soul_binder")
                || containsLower(blockId, pStart, pEnd, "painting_machine")
                || containsLower(blockId, pStart, pEnd, "imbuement_chamber")
                || containsLower(blockId, pStart, pEnd, "enchanting_apparatus")
                || hasPathToken(blockId, pStart, pEnd, "pedestal")
                || hasPathToken(blockId, pStart, pEnd, "altar")
                || hasPathToken(blockId, pStart, pEnd, "spawner")
                || hasPathToken(blockId, pStart, pEnd, "waystone")
                || hasPathToken(blockId, pStart, pEnd, "pipe")
                || hasPathToken(blockId, pStart, pEnd, "conduit")
                || hasPathToken(blockId, pStart, pEnd, "duct");
    }

    private static boolean hasPathToken(String s, int start, int end, String lowerToken) {
        int tLen = lowerToken.length();
        if (tLen == 0 || (end - start) < tLen) {
            return false;
        }
        int pos = start;
        while (pos < end) {
            int sep = s.indexOf('_', pos);
            int tokEnd = (sep >= pos && sep < end) ? sep : end;
            if ((tokEnd - pos) == tLen && equalsLower(s, pos, tokEnd, lowerToken)) {
                return true;
            }
            if (tokEnd >= end) {
                break;
            }
            pos = tokEnd + 1;
        }
        return false;
    }

    /**
     * Runtime guard combining {@link #isProtectedNonStorageBlockId(String)} with vanilla functional
     * {@link BlockEntity} superclass checks and zero-dependency BotanyPots class-name checks.
     */
    public static boolean isProtectedNonStorageContainer(BlockState state, BlockEntity be, String blockId) {
        if (isProtectedNonStorageBlockId(blockId)) {
            return true;
        }
        if (be != null) {
            if (be instanceof AbstractFurnaceBlockEntity
                    || be instanceof BrewingStandBlockEntity
                    || be instanceof JukeboxBlockEntity
                    || be instanceof ChiseledBookShelfBlockEntity
                    || be instanceof LecternBlockEntity
                    || be instanceof DecoratedPotBlockEntity
                    || be instanceof CampfireBlockEntity
                    || be instanceof CrafterBlockEntity
                    || be instanceof BrushableBlockEntity) {
                return true;
            }
            String clsName = be.getClass().getName();
            if (containsLower(clsName, 0, clsName.length(), "botanypot")) {
                return true;
            }
        }
        return false;
    }

    private static final Direction[] ALL_DIRECTIONS = Direction.values();

    /**
     * Defense-in-depth {@link WorldlyContainer} slot guard: for a plain {@link Container} all slots
     * are accessible; for a {@link WorldlyContainer} (such as Shulker Boxes, Botany Pots, or modded
     * sided machines), a slot may only be listed or extracted if at least one face exposes it via
     * {@link WorldlyContainer#getSlotsForFace(Direction)} AND permits extraction via
     * {@link WorldlyContainer#canTakeItemThroughFace(int, ItemStack, Direction)}.
     */
    public static boolean canSafelyReadOrExtractSlot(Container container, int slot, ItemStack stack) {
        if (container == null || stack == null || stack.isEmpty()) {
            return false;
        }
        if (!(container instanceof WorldlyContainer wc)) {
            return true;
        }
        return canTakeThroughAnyFace(wc, slot, stack);
    }

    static boolean canTakeThroughAnyFace(WorldlyContainer wc, int slot, ItemStack stack) {
        if (wc == null || stack == null) {
            return false;
        }
        for (int d = 0; d < ALL_DIRECTIONS.length; d++) {
            Direction dir = ALL_DIRECTIONS[d];
            int[] faceSlots = wc.getSlotsForFace(dir);
            if (faceSlots == null || faceSlots.length == 0) {
                continue;
            }
            for (int k = 0; k < faceSlots.length; k++) {
                if (faceSlots[k] == slot) {
                    if (wc.canTakeItemThroughFace(slot, stack, dir)) {
                        return true;
                    }
                    break;
                }
            }
        }
        return false;
    }

    /**
     * Defense-in-depth {@link WorldlyContainer} insertion guard: verifies both
     * {@link Container#canPlaceItem(int, ItemStack)} and, when {@code container} implements
     * {@link WorldlyContainer}, that at least one face exposes {@code slot} via
     * {@link WorldlyContainer#getSlotsForFace(Direction)} AND permits insertion via
     * {@link WorldlyContainer#canPlaceItemThroughFace(int, ItemStack, Direction)}.
     */
    public static boolean canSafelyInsertSlot(Container container, int slot, ItemStack stack) {
        if (container == null || stack == null || stack.isEmpty()) {
            return false;
        }
        if (!container.canPlaceItem(slot, stack)) {
            return false;
        }
        if (!(container instanceof WorldlyContainer wc)) {
            return true;
        }
        return canPlaceThroughAnyFace(wc, slot, stack);
    }

    static boolean canPlaceThroughAnyFace(WorldlyContainer wc, int slot, ItemStack stack) {
        if (wc == null || stack == null) {
            return false;
        }
        for (int d = 0; d < ALL_DIRECTIONS.length; d++) {
            Direction dir = ALL_DIRECTIONS[d];
            int[] faceSlots = wc.getSlotsForFace(dir);
            if (faceSlots == null || faceSlots.length == 0) {
                continue;
            }
            for (int k = 0; k < faceSlots.length; k++) {
                if (faceSlots[k] == slot) {
                    if (wc.canPlaceItemThroughFace(slot, stack, dir)) {
                        return true;
                    }
                    break;
                }
            }
        }
        return false;
    }

    static boolean isSlotExposedOnAnyFace(WorldlyContainer wc, int slot) {
        for (int d = 0; d < ALL_DIRECTIONS.length; d++) {
            int[] faceSlots = wc.getSlotsForFace(ALL_DIRECTIONS[d]);
            if (faceSlots == null) {
                continue;
            }
            for (int k = 0; k < faceSlots.length; k++) {
                if (faceSlots[k] == slot) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean isStorageBlockEntity(
            ServerLevel level,
            BlockPos pos,
            BlockState state,
            BlockEntity be,
            String blockId,
            Direction[] preferredCapDirOut
    ) {
        if (Ae2ReflectBackend.tryCreate(level, pos, be, null) != null) {
            return true;
        }
        if (Rs2ReflectBackend.tryCreate(level, pos, be, null) != null) {
            return true;
        }
        if (SsnReflectBackend.tryCreate(level, pos, be, null) != null) {
            return true;
        }
        if (isProtectedNonStorageContainer(state, be, blockId)) {
            return false;
        }
        if (be instanceof Container || state.getBlock() instanceof ChestBlock) {
            return true;
        }
        if (probeItemCapability(level, pos, null, preferredCapDirOut) != null) {
            return true;
        }
        if (SophisticatedReflectBackend.tryCreate(be) != null) {
            return true;
        }
        return StorageDrawersReflectBackend.tryCreate(be) != null;
    }

    private static List<DiscoveredEndpoint> discoverNearbyEndpoints(
            ServerLevel level,
            BlockPos center,
            int radius
    ) {
        List<CachedStorageBlock> cachedBlocks = getOrScanCachedBlocks(level, center, radius);
        if (cachedBlocks.isEmpty()) {
            return List.of();
        }

        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int ySpan = Math.min(radius, MAX_Y_SPAN);
        int minY = Math.max(level.getMinY(), cy - ySpan);
        int maxY = Math.min(level.getMaxY() - 1, cy + ySpan);

        // Filter cached blocks to the exact requested bounding box and sort nearest-first before
        // deduplicating multi-block networks/double chests so the closest terminal half wins.
        List<CachedStorageBlock> inRange = new ArrayList<>(cachedBlocks.size());
        for (int i = 0, n = cachedBlocks.size(); i < n; i++) {
            CachedStorageBlock blk = cachedBlocks.get(i);
            BlockPos p = blk.pos();
            if (Math.abs(p.getX() - cx) <= radius && Math.abs(p.getZ() - cz) <= radius
                    && p.getY() >= minY && p.getY() <= maxY) {
                inRange.add(blk);
            }
        }
        if (inRange.isEmpty()) {
            return List.of();
        }
        inRange.sort(Comparator.comparingDouble(b -> b.pos().distSqr(center)));

        List<DiscoveredEndpoint> found = new ArrayList<>(inRange.size());
        DedupeContext dedupe = new DedupeContext();
        for (int i = 0, n = inRange.size(); i < n; i++) {
            CachedStorageBlock blk = inRange.get(i);
            StorageAdapter adapter = resolveAdapterAt(level, blk.pos(), dedupe, blk.preferredCapDir());
            if (adapter == null) {
                continue;
            }
            double dist = Math.sqrt(blk.pos().distSqr(center));
            found.add(new DiscoveredEndpoint(
                    blk.pos(),
                    blk.blockId(),
                    adapter.backendName(),
                    dist,
                    isTerminalBackend(adapter.backendName()),
                    adapter.supportsAutocraft(),
                    adapter
            ));
        }

        found.sort(Comparator.comparingInt((DiscoveredEndpoint e) -> backendPriorityTier(e.backend(), e.isTerminal()))
                .thenComparingDouble(DiscoveredEndpoint::distance));
        return found;
    }

    /**
     * Resolves the best {@link StorageAdapter} for the block at {@code pos}, optionally deduplicating
     * multi-block double chests and digital storage networks via {@code dedupe}.
     */
    private static StorageAdapter resolveAdapterAt(
            ServerLevel level,
            BlockPos pos,
            DedupeContext dedupe,
            Direction preferredCapDir
    ) {
        BlockState state = level.getBlockState(pos);
        if (state.isAir() || !state.hasBlockEntity()) {
            return null;
        }
        BlockEntity be = level.getBlockEntity(pos);
        if (be == null) {
            return null;
        }

        // 1. AE2 ME Network (ClassValue MethodHandle reflection, deduplicated by IGrid identity)
        StorageAdapter ae2 = Ae2ReflectBackend.tryCreate(level, pos, be, dedupe);
        if (ae2 != null) {
            return ae2;
        }

        // 2. Refined Storage 2 Network (ClassValue MethodHandle reflection, deduplicated by Network)
        StorageAdapter rs2 = Rs2ReflectBackend.tryCreate(level, pos, be, dedupe);
        if (rs2 != null) {
            return rs2;
        }

        // 3. Simple Storage Network (ClassValue MethodHandle reflection, deduplicated by master pos)
        StorageAdapter ssn = SsnReflectBackend.tryCreate(level, pos, be, dedupe);
        if (ssn != null) {
            return ssn;
        }

        // Guard: never treat Botany Pots, furnaces, processing machines, pipes, or trash cans as storage.
        Identifier bid = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        String blockId = bid != null ? bid.toString() : "";
        if (isProtectedNonStorageContainer(state, be, blockId)) {
            return null;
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
        ResourceHandler<ItemResource> cap = probeItemCapability(level, pos, preferredCapDir, null);
        if (cap != null) {
            return new NeoForgeCapabilityAdapter(cap);
        }

        // 7. Sophisticated Storage reflection fallback when capability is side-restricted/absent
        StorageAdapter soph = SophisticatedReflectBackend.tryCreate(be);
        if (soph != null) {
            return soph;
        }

        // 8. Storage Drawers reflection fallback when capability is absent
        return StorageDrawersReflectBackend.tryCreate(be);
    }

    private static ResourceHandler<ItemResource> probeItemCapability(
            ServerLevel level,
            BlockPos pos,
            Direction preferredDir,
            Direction[] foundDirOut
    ) {
        if (preferredDir != null) {
            try {
                ResourceHandler<ItemResource> handler = level.getCapability(Capabilities.Item.BLOCK, pos, preferredDir);
                if (handler != null && handler.size() > 0) {
                    if (foundDirOut != null) {
                        foundDirOut[0] = preferredDir;
                    }
                    return handler;
                }
            } catch (Throwable ignored) {
            }
        }
        for (Direction dir : PROBE_DIRECTIONS) {
            if (dir == preferredDir && preferredDir != null) {
                continue;
            }
            try {
                ResourceHandler<ItemResource> handler = level.getCapability(Capabilities.Item.BLOCK, pos, dir);
                if (handler != null && handler.size() > 0) {
                    if (foundDirOut != null) {
                        foundDirOut[0] = dir;
                    }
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

        default int withdrawBatch(
                CompanionInventory inv,
                List<BatchNeed> needs,
                Map<String, Integer> movedByItem
        ) {
            int total = 0;
            for (int i = 0, n = needs.size(); i < n; i++) {
                BatchNeed need = needs.get(i);
                if (need.remaining <= 0) {
                    continue;
                }
                int moved = withdraw(inv, need.query, need.remaining, movedByItem);
                if (moved > 0) {
                    need.remaining -= moved;
                    need.moved += moved;
                    total += moved;
                }
            }
            return total;
        }

        int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem);

        default int depositBatch(
                CompanionInventory inv,
                List<String> filters,
                Map<String, Integer> movedByItem
        ) {
            int total = 0;
            for (int i = 0, n = filters.size(); i < n; i++) {
                total += deposit(inv, filters.get(i), movedByItem);
            }
            return total;
        }

        default boolean containsAnyItemId(Set<String> itemIds) {
            Map<String, StockEntry> stock = listStock("", 64);
            for (String id : itemIds) {
                if (stock.containsKey(id)) {
                    return true;
                }
            }
            return false;
        }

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
                if (st.isEmpty() || !canSafelyReadOrExtractSlot(container, i, st)
                        || !matchesStackQuery(st, queryFilter)) {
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
                if (!st.isEmpty() && canSafelyReadOrExtractSlot(container, i, st)
                        && matchesStackQuery(st, queryFilter)) {
                    total = safeAdd(total, st.getCount());
                }
            }
            return total;
        }

        @Override
        public boolean containsAnyItemId(Set<String> itemIds) {
            int size = container.getContainerSize();
            for (int i = 0; i < size; i++) {
                ItemStack st = container.getItem(i);
                if (!st.isEmpty() && canSafelyReadOrExtractSlot(container, i, st)
                        && itemIds.contains(itemIdOf(st))) {
                    return true;
                }
            }
            return false;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            int remaining = maxCount;
            int moved = 0;
            int size = container.getContainerSize();
            for (int i = 0; i < size && remaining > 0; i++) {
                ItemStack stack = container.getItem(i);
                if (stack.isEmpty() || !canSafelyReadOrExtractSlot(container, i, stack)
                        || !matchesStackQuery(stack, queryFilter)) {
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
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            int totalMoved = 0;
            int size = container.getContainerSize();
            for (int i = 0; i < size; i++) {
                ItemStack stack = container.getItem(i);
                if (stack.isEmpty() || !canSafelyReadOrExtractSlot(container, i, stack)) {
                    continue;
                }
                boolean anyOpen = false;
                for (int k = 0, n = needs.size(); k < n && !stack.isEmpty(); k++) {
                    BatchNeed need = needs.get(k);
                    if (need.remaining <= 0) {
                        continue;
                    }
                    anyOpen = true;
                    if (!matchesStackQuery(stack, need.query)) {
                        continue;
                    }
                    int want = Math.min(need.remaining, stack.getCount());
                    ItemStack leftover = inv.addItem(stack.copyWithCount(want));
                    int accepted = want - leftover.getCount();
                    if (accepted > 0) {
                        String id = itemIdOf(stack);
                        stack.shrink(accepted);
                        container.setItem(i, stack.isEmpty() ? ItemStack.EMPTY : stack);
                        need.remaining -= accepted;
                        need.moved += accepted;
                        totalMoved += accepted;
                        if (!id.isEmpty()) {
                            movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                        }
                    }
                }
                if (!anyOpen) {
                    break;
                }
            }
            if (totalMoved > 0) {
                container.setChanged();
            }
            return totalMoved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            int moved = depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
            if (moved > 0) {
                container.setChanged();
            }
            return moved;
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            int moved = depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
            if (moved > 0) {
                container.setChanged();
            }
            return moved;
        }

        private int insertStack(ItemStack stack) {
            int before = stack.getCount();
            ItemStack leftover = insertIntoVanillaContainer(container, stack.copy());
            return before - leftover.getCount();
        }

        @Override
        public boolean hasSpaceHint() {
            int size = container.getContainerSize();
            WorldlyContainer wc = (container instanceof WorldlyContainer w) ? w : null;
            for (int i = 0; i < size; i++) {
                if (wc != null && !isSlotExposedOnAnyFace(wc, i)) {
                    continue;
                }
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
        public boolean containsAnyItemId(Set<String> itemIds) {
            int size = handler.size();
            for (int slot = 0; slot < size; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res == null || res.isEmpty() || handler.getAmountAsInt(slot) <= 0) {
                    continue;
                }
                if (itemIds.contains(itemIdOf(res.toStack(1)))) {
                    return true;
                }
            }
            return false;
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
                int got = extractSlotIntoInventory(slot, res, sample, available, remaining, inv, movedByItem);
                if (got > 0) {
                    moved += got;
                    remaining -= got;
                }
            }
            return moved;
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            int totalMoved = 0;
            int size = handler.size();
            for (int slot = 0; slot < size; slot++) {
                ItemResource res = handler.getResource(slot);
                if (res == null || res.isEmpty()) {
                    continue;
                }
                int available = handler.getAmountAsInt(slot);
                if (available <= 0) {
                    continue;
                }
                ItemStack sample = res.toStack(1);
                boolean anyOpen = false;
                for (int k = 0, n = needs.size(); k < n && available > 0; k++) {
                    BatchNeed need = needs.get(k);
                    if (need.remaining <= 0) {
                        continue;
                    }
                    anyOpen = true;
                    if (!matchesStackQuery(sample, need.query)) {
                        continue;
                    }
                    int got = extractSlotIntoInventory(slot, res, sample, available, need.remaining, inv, movedByItem);
                    if (got > 0) {
                        available -= got;
                        need.remaining -= got;
                        need.moved += got;
                        totalMoved += got;
                    }
                }
                if (!anyOpen) {
                    break;
                }
            }
            return totalMoved;
        }

        private int extractSlotIntoInventory(
                int slot, ItemResource res, ItemStack sample, int available, int wantLimit,
                CompanionInventory inv, Map<String, Integer> movedByItem
        ) {
            String id = itemIdOf(sample);
            int maxPerPull = Math.min(wantLimit, available);
            int maxStack = Math.max(1, sample.getMaxStackSize());
            int moved = 0;
            while (maxPerPull > 0) {
                int chunk = Math.min(maxPerPull, maxStack);
                int space = computeInventorySpaceFor(inv, sample, chunk);
                if (space <= 0) {
                    break;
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
                maxPerPull -= extracted;
                if (!id.isEmpty()) {
                    movedByItem.merge(id, extracted, CompanionStorageNetworkBridge::safeAdd);
                }
            }
            return moved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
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
    // Reflection Backend 1: AE2 ME Network (Zero Hard Dependency, MethodHandles)
    // =========================================================================

    private static final class Ae2ReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsInWorldGridNodeHost;
        private static Class<?> clsIPartHost;
        private static Class<?> clsAEItemKey;
        private static Object aeKeyFilterNone;
        private static Object actionableModulate;
        private static Object actionableSimulate;
        private static Object emptyActionSource;

        // Pre-resolved typed MethodHandles (zero boxing, zero varargs Object[] allocation)
        private static MethodHandle mhHostGetGridNode;        // (Object, Direction) -> Object
        private static MethodHandle mhPartHostGetPart;        // (Object, Direction) -> Object
        private static MethodHandle mhNodeGetGrid;            // (Object) -> Object
        private static MethodHandle mhGridGetStorageService;  // (Object) -> Object
        private static MethodHandle mhGridGetCraftingService; // (Object) -> Object
        private static MethodHandle mhStorageGetInventory;    // (Object) -> Object
        private static MethodHandle mhMeStorageGetAvailable;  // (Object) -> Object
        private static MethodHandle mhMeStorageExtract;       // (Object, Object, long, Object, Object) -> long
        private static MethodHandle mhMeStorageInsert;        // (Object, Object, long, Object, Object) -> long
        private static MethodHandle mhAeItemKeyOfStack;       // (ItemStack) -> Object
        private static MethodHandle mhAeItemKeyToStack;       // (Object, int) -> ItemStack
        private static MethodHandle mhCraftingGetCraftables1; // (Object, Object) -> Object
        private static MethodHandle mhCraftingGetCraftables0; // (Object) -> Object
        private static MethodHandle mhCraftingBeginCalc;
        private static Class<?>[] craftingBeginCalcParamTypes;
        private static MethodHandle mhCraftingSubmitJob;
        private static Class<?>[] craftingSubmitJobParamTypes;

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
                    Class<?> clsIGridNode = Class.forName("appeng.api.networking.IGridNode");
                    Class<?> clsIGrid = Class.forName("appeng.api.networking.IGrid");
                    clsAEItemKey = Class.forName("appeng.api.stacks.AEItemKey");
                    Class<?> clsAEKey = Class.forName("appeng.api.stacks.AEKey");
                    Class<?> clsAEKeyFilter = tryLoadClass("appeng.api.storage.AEKeyFilter");
                    Class<?> clsActionable = Class.forName("appeng.api.config.Actionable");
                    Class<?> clsIActionSource = Class.forName("appeng.api.networking.security.IActionSource");
                    Class<?> clsStorageService = Class.forName("appeng.api.networking.storage.IStorageService");
                    Class<?> clsMeStorage = Class.forName("appeng.api.storage.MEStorage");
                    Class<?> clsCraftingService = Class.forName("appeng.api.networking.crafting.ICraftingService");

                    mhHostGetGridNode = unreflectAdapted(
                            clsInWorldGridNodeHost.getMethod("getGridNode", Direction.class),
                            MethodType.methodType(Object.class, Object.class, Direction.class));
                    if (clsIPartHost != null) {
                        mhPartHostGetPart = unreflectAdapted(
                                clsIPartHost.getMethod("getPart", Direction.class),
                                MethodType.methodType(Object.class, Object.class, Direction.class));
                    }
                    mhNodeGetGrid = unreflectAdapted(
                            clsIGridNode.getMethod("getGrid"),
                            MethodType.methodType(Object.class, Object.class));
                    mhGridGetStorageService = unreflectAdapted(
                            clsIGrid.getMethod("getStorageService"),
                            MethodType.methodType(Object.class, Object.class));
                    mhGridGetCraftingService = unreflectAdapted(
                            clsIGrid.getMethod("getCraftingService"),
                            MethodType.methodType(Object.class, Object.class));
                    mhStorageGetInventory = unreflectAdapted(
                            clsStorageService.getMethod("getInventory"),
                            MethodType.methodType(Object.class, Object.class));
                    mhMeStorageGetAvailable = unreflectAdapted(
                            clsMeStorage.getMethod("getAvailableStacks"),
                            MethodType.methodType(Object.class, Object.class));
                    mhMeStorageExtract = unreflectAdapted(
                            clsMeStorage.getMethod("extract", clsAEKey, long.class, clsActionable, clsIActionSource),
                            MethodType.methodType(long.class, Object.class, Object.class, long.class, Object.class, Object.class));
                    mhMeStorageInsert = unreflectAdapted(
                            clsMeStorage.getMethod("insert", clsAEKey, long.class, clsActionable, clsIActionSource),
                            MethodType.methodType(long.class, Object.class, Object.class, long.class, Object.class, Object.class));
                    mhAeItemKeyOfStack = unreflectAdapted(
                            clsAEItemKey.getMethod("of", ItemStack.class),
                            MethodType.methodType(Object.class, ItemStack.class));
                    mhAeItemKeyToStack = unreflectAdapted(
                            clsAEItemKey.getMethod("toStack", int.class),
                            MethodType.methodType(ItemStack.class, Object.class, int.class));

                    actionableModulate = Enum.valueOf(clsActionable.asSubclass(Enum.class), "MODULATE");
                    actionableSimulate = Enum.valueOf(clsActionable.asSubclass(Enum.class), "SIMULATE");
                    emptyActionSource = clsIActionSource.getMethod("empty").invoke(null);

                    if (clsAEKeyFilter != null) {
                        aeKeyFilterNone = clsAEKeyFilter.getMethod("none").invoke(null);
                        mhCraftingGetCraftables1 = unreflectAdapted(
                                clsCraftingService.getMethod("getCraftables", clsAEKeyFilter),
                                MethodType.methodType(Object.class, Object.class, Object.class));
                    } else {
                        Method m0 = findMethodByName(clsCraftingService, "getCraftables", 0);
                        if (m0 != null) {
                            mhCraftingGetCraftables0 = unreflectAdapted(
                                    m0, MethodType.methodType(Object.class, Object.class));
                        }
                    }

                    Method mBegin = findMethodByName(clsCraftingService, "beginCraftingCalculation", 5);
                    if (mBegin == null) {
                        mBegin = findMethodByName(clsCraftingService, "beginCraftingCalculation", -1);
                    }
                    if (mBegin != null) {
                        craftingBeginCalcParamTypes = mBegin.getParameterTypes();
                        mhCraftingBeginCalc = unreflectRaw(mBegin);
                    }
                    Method mSubmit = findMethodByName(clsCraftingService, "submitJob", 5);
                    if (mSubmit == null) {
                        mSubmit = findMethodByName(clsCraftingService, "submitJob", -1);
                    }
                    if (mSubmit != null) {
                        craftingSubmitJobParamTypes = mSubmit.getParameterTypes();
                        mhCraftingSubmitJob = unreflectRaw(mSubmit);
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
            if (!available || be == null || clsIPartHost == null || mhPartHostGetPart == null
                    || !clsIPartHost.isInstance(be)) {
                return false;
            }
            try {
                for (Direction d : Direction.values()) {
                    Object part = mhPartHostGetPart.invokeExact((Object) be, d);
                    if (part != null && REFLECT_META.get(part.getClass()).isAe2CraftingTerminalPart) {
                        return true;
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
                Object storageSvc = mhGridGetStorageService.invokeExact(grid);
                if (storageSvc == null) {
                    return null;
                }
                Object meStorage = mhStorageGetInventory.invokeExact(storageSvc);
                if (meStorage == null) {
                    return null;
                }
                Object craftingSvc = mhGridGetCraftingService.invokeExact(grid);
                return new Ae2ReflectBackend(grid, meStorage, craftingSvc);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 reflection probe failed at {}: {}", pos, t.toString());
                return null;
            }
        }

        private static Object extractGrid(BlockEntity be) throws Throwable {
            if (clsInWorldGridNodeHost.isInstance(be)) {
                for (Direction d : PROBE_DIRECTIONS) {
                    Object node = mhHostGetGridNode.invokeExact((Object) be, d);
                    if (node != null) {
                        Object g = mhNodeGetGrid.invokeExact(node);
                        if (g != null) {
                            return g;
                        }
                    }
                }
            }
            if (clsIPartHost != null && mhPartHostGetPart != null && clsIPartHost.isInstance(be)) {
                for (Direction d : PROBE_DIRECTIONS) {
                    Object part = mhPartHostGetPart.invokeExact((Object) be, d);
                    if (part != null) {
                        MethodHandle mhNode = REFLECT_META.get(part.getClass()).mhGetGridNode0;
                        if (mhNode != null) {
                            Object node = mhNode.invokeExact(part);
                            if (node != null) {
                                Object g = mhNodeGetGrid.invokeExact(node);
                                if (g != null) {
                                    return g;
                                }
                            }
                        }
                    }
                }
            }
            // Fallback: IGridConnectedBlockEntity.getMainNode().getGrid() via ClassValue cache
            MethodHandle mhMainNode = REFLECT_META.get(be.getClass()).mhGetMainNode0;
            if (mhMainNode != null) {
                Object managed = mhMainNode.invokeExact((Object) be);
                if (managed != null) {
                    MethodHandle mhGrid = REFLECT_META.get(managed.getClass()).mhGetGrid0;
                    if (mhGrid != null) {
                        Object g = mhGrid.invokeExact(managed);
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
                Object keyCounter = mhMeStorageGetAvailable.invokeExact(meStorage);
                if (keyCounter instanceof Iterable<?> iterable) {
                    Class<?> lastEntryClass = null;
                    ReflectClassMeta entryMeta = null;
                    for (Object entry : iterable) {
                        if (entry == null) {
                            continue;
                        }
                        Class<?> ec = entry.getClass();
                        if (ec != lastEntryClass) {
                            lastEntryClass = ec;
                            entryMeta = REFLECT_META.get(ec);
                        }
                        if (entryMeta.mhGetKey0 == null || entryMeta.mhGetLongValue0 == null) {
                            continue;
                        }
                        Object key = entryMeta.mhGetKey0.invokeExact(entry);
                        if (!clsAEItemKey.isInstance(key)) {
                            continue;
                        }
                        long rawCount = (long) entryMeta.mhGetLongValue0.invokeExact(entry);
                        if (rawCount <= 0L) {
                            continue;
                        }
                        ItemStack stack = (ItemStack) mhAeItemKeyToStack.invokeExact(key, 1);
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
            try {
                Object keyCounter = mhMeStorageGetAvailable.invokeExact(meStorage);
                if (keyCounter instanceof Iterable<?> iterable) {
                    Class<?> lastEntryClass = null;
                    ReflectClassMeta entryMeta = null;
                    for (Object entry : iterable) {
                        if (entry == null) {
                            continue;
                        }
                        Class<?> ec = entry.getClass();
                        if (ec != lastEntryClass) {
                            lastEntryClass = ec;
                            entryMeta = REFLECT_META.get(ec);
                        }
                        if (entryMeta.mhGetKey0 == null || entryMeta.mhGetLongValue0 == null) {
                            continue;
                        }
                        Object key = entryMeta.mhGetKey0.invokeExact(entry);
                        if (!clsAEItemKey.isInstance(key)) {
                            continue;
                        }
                        long rawCount = (long) entryMeta.mhGetLongValue0.invokeExact(entry);
                        if (rawCount <= 0L) {
                            continue;
                        }
                        ItemStack stack = (ItemStack) mhAeItemKeyToStack.invokeExact(key, 1);
                        if (stack != null && !stack.isEmpty() && matchesStackQuery(stack, queryFilter)) {
                            total = safeAdd(total, (int) Math.min(Integer.MAX_VALUE, rawCount));
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 countMatching error: {}", t.toString());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            BatchNeed single = new BatchNeed(queryFilter, maxCount);
            return withdrawBatch(inv, List.of(single), movedByItem);
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            int totalMoved = 0;
            try {
                Object keyCounter = mhMeStorageGetAvailable.invokeExact(meStorage);
                if (!(keyCounter instanceof Iterable<?> iterable)) {
                    return 0;
                }
                // Snapshot matching keys in ONE pass over KeyCounter before mutating MEStorage
                List<Object> candidateKeys = new ArrayList<>();
                List<ItemStack> candidateSamples = new ArrayList<>();
                Class<?> lastEntryClass = null;
                ReflectClassMeta entryMeta = null;
                for (Object entry : iterable) {
                    if (entry == null) {
                        continue;
                    }
                    Class<?> ec = entry.getClass();
                    if (ec != lastEntryClass) {
                        lastEntryClass = ec;
                        entryMeta = REFLECT_META.get(ec);
                    }
                    if (entryMeta.mhGetKey0 == null || entryMeta.mhGetLongValue0 == null) {
                        continue;
                    }
                    Object key = entryMeta.mhGetKey0.invokeExact(entry);
                    if (!clsAEItemKey.isInstance(key)) {
                        continue;
                    }
                    long avail = (long) entryMeta.mhGetLongValue0.invokeExact(entry);
                    if (avail <= 0L) {
                        continue;
                    }
                    ItemStack sample = (ItemStack) mhAeItemKeyToStack.invokeExact(key, 1);
                    if (sample == null || sample.isEmpty()) {
                        continue;
                    }
                    for (int k = 0, n = needs.size(); k < n; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining > 0 && matchesStackQuery(sample, need.query)) {
                            candidateKeys.add(key);
                            candidateSamples.add(sample);
                            break;
                        }
                    }
                }

                for (int i = 0, cSize = candidateKeys.size(); i < cSize; i++) {
                    Object key = candidateKeys.get(i);
                    ItemStack sample = candidateSamples.get(i);
                    String id = itemIdOf(sample);
                    int maxStack = Math.max(1, sample.getMaxStackSize());
                    for (int k = 0, n = needs.size(); k < n; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining <= 0 || !matchesStackQuery(sample, need.query)) {
                            continue;
                        }
                        int space = computeInventorySpaceFor(inv, sample, need.remaining);
                        if (space <= 0) {
                            continue;
                        }
                        long sim = (long) mhMeStorageExtract.invokeExact(
                                meStorage, key, (long) space, actionableSimulate, emptyActionSource);
                        if (sim <= 0L) {
                            continue;
                        }
                        long extracted = (long) mhMeStorageExtract.invokeExact(
                                meStorage, key, sim, actionableModulate, emptyActionSource);
                        if (extracted <= 0L) {
                            continue;
                        }
                        int left = (int) extracted;
                        int acceptedTotal = 0;
                        while (left > 0) {
                            int chunk = Math.min(left, maxStack);
                            ItemStack stack = (ItemStack) mhAeItemKeyToStack.invokeExact(key, chunk);
                            ItemStack leftover = inv.addItem(stack);
                            acceptedTotal += (chunk - leftover.getCount());
                            if (!leftover.isEmpty()) {
                                Object backKey = mhAeItemKeyOfStack.invokeExact(leftover);
                                if (backKey != null) {
                                    long ignoredBack = (long) mhMeStorageInsert.invokeExact(
                                            meStorage, backKey, (long) leftover.getCount(),
                                            actionableModulate, emptyActionSource);
                                }
                                break;
                            }
                            left -= chunk;
                        }
                        if (acceptedTotal > 0) {
                            need.remaining -= acceptedTotal;
                            need.moved += acceptedTotal;
                            totalMoved += acceptedTotal;
                            if (!id.isEmpty()) {
                                movedByItem.merge(id, acceptedTotal, CompanionStorageNetworkBridge::safeAdd);
                            }
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 withdraw error: {}", t.toString());
            }
            return totalMoved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
            try {
                Object key = mhAeItemKeyOfStack.invokeExact(stack);
                if (key == null) {
                    return 0;
                }
                long inserted = (long) mhMeStorageInsert.invokeExact(
                        meStorage, key, (long) stack.getCount(), actionableModulate, emptyActionSource);
                return (int) Math.min(stack.getCount(), Math.max(0L, inserted));
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 deposit error: {}", t.toString());
                return 0;
            }
        }

        @Override
        public Set<String> getAutocraftableItems() {
            Set<String> out = new LinkedHashSet<>();
            if (craftingService == null || (mhCraftingGetCraftables1 == null && mhCraftingGetCraftables0 == null)) {
                return out;
            }
            try {
                Object result = invokeGetCraftables();
                if (result instanceof Iterable<?> iterable) {
                    for (Object key : iterable) {
                        if (!clsAEItemKey.isInstance(key)) {
                            continue;
                        }
                        ItemStack stack = (ItemStack) mhAeItemKeyToStack.invokeExact(key, 1);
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

        private Object invokeGetCraftables() throws Throwable {
            if (mhCraftingGetCraftables1 != null) {
                return mhCraftingGetCraftables1.invokeExact(craftingService, aeKeyFilterNone);
            }
            return mhCraftingGetCraftables0.invokeExact(craftingService);
        }

        @Override
        @SuppressWarnings({"unchecked", "rawtypes"})
        public AutocraftOutcome requestAutocraft(ServerLevel level, String itemQuery, int count) {
            if (craftingService == null || mhCraftingBeginCalc == null || mhCraftingSubmitJob == null) {
                return new AutocraftOutcome(false, "", "UNSUPPORTED", "AE2 ICraftingService methods unavailable");
            }
            try {
                Object targetKey = findMatchingCraftableKey(itemQuery);
                if (targetKey == null) {
                    return new AutocraftOutcome(false, itemQuery, "NOT_CRAFTABLE",
                            "No AE2 autocrafting pattern matches '" + itemQuery + "'");
                }
                ItemStack sample = (ItemStack) mhAeItemKeyToStack.invokeExact(targetKey, 1);
                String resolvedId = itemIdOf(sample);

                Class<?>[] paramTypes = craftingBeginCalcParamTypes;
                Object[] invokeArgs = new Object[paramTypes.length + 1];
                invokeArgs[0] = craftingService;
                for (int i = 0; i < paramTypes.length; i++) {
                    Class<?> pt = paramTypes[i];
                    if (Level.class.isAssignableFrom(pt)) {
                        invokeArgs[i + 1] = level;
                    } else if (pt.getSimpleName().contains("CraftingSimulationRequester")
                            || (pt.isInterface() && pt.getName().contains("appeng.api.networking.crafting"))) {
                        invokeArgs[i + 1] = java.lang.reflect.Proxy.newProxyInstance(
                                pt.getClassLoader(),
                                new Class<?>[]{pt},
                                (proxy, method, mArgs) -> "getActionSource".equals(method.getName())
                                        ? emptyActionSource : null
                        );
                    } else if (pt.getName().equals("appeng.api.stacks.AEKey")) {
                        invokeArgs[i + 1] = targetKey;
                    } else if (pt == long.class || pt == Long.class) {
                        invokeArgs[i + 1] = (long) count;
                    } else if (pt.isEnum() && pt.getSimpleName().contains("CalculationStrategy")) {
                        invokeArgs[i + 1] = Enum.valueOf(pt.asSubclass(Enum.class), "REPORT_MISSING_ITEMS");
                    }
                }

                Object futureObj = mhCraftingBeginCalc.invokeWithArguments(invokeArgs);
                if (!(futureObj instanceof Future<?> future)) {
                    return new AutocraftOutcome(false, resolvedId, "CALC_FAILED", "AE2 calculation did not return a Future");
                }
                Object plan = future.get(2500L, TimeUnit.MILLISECONDS);
                if (plan == null) {
                    return new AutocraftOutcome(false, resolvedId, "CALC_FAILED", "AE2 crafting plan was null");
                }
                ReflectClassMeta planMeta = REFLECT_META.get(plan.getClass());
                if (planMeta.mhSimulation0 != null && (boolean) planMeta.mhSimulation0.invokeExact(plan)) {
                    return new AutocraftOutcome(false, resolvedId, "MISSING_INGREDIENTS",
                            "AE2 network is missing ingredients to autocraft " + count + "x " + resolvedId);
                }

                Class<?>[] submitParams = craftingSubmitJobParamTypes;
                Object[] submitArgs = new Object[submitParams.length + 1];
                submitArgs[0] = craftingService;
                for (int i = 0; i < submitParams.length; i++) {
                    Class<?> pt = submitParams[i];
                    if (pt.isInstance(plan)) {
                        submitArgs[i + 1] = plan;
                    } else if (pt.isInstance(emptyActionSource)) {
                        submitArgs[i + 1] = emptyActionSource;
                    } else if (pt == boolean.class || pt == Boolean.class) {
                        submitArgs[i + 1] = Boolean.FALSE;
                    } else {
                        submitArgs[i + 1] = null;
                    }
                }
                Object submitRes = mhCraftingSubmitJob.invokeWithArguments(submitArgs);
                if (submitRes != null) {
                    ReflectClassMeta resMeta = REFLECT_META.get(submitRes.getClass());
                    if (resMeta.mhSuccessful0 != null && (boolean) resMeta.mhSuccessful0.invokeExact(submitRes)) {
                        return new AutocraftOutcome(true, resolvedId, "SUBMITTED",
                                "Submitted AE2 autocraft job for " + count + "x " + resolvedId);
                    }
                    Object errCode = resMeta.mhErrorCode0 != null ? resMeta.mhErrorCode0.invokeExact(submitRes) : null;
                    String status = errCode != null ? errCode.toString() : "SUBMIT_FAILED";
                    return new AutocraftOutcome(false, resolvedId, status,
                            "AE2 autocraft submission failed: " + status);
                }
                return new AutocraftOutcome(false, resolvedId, "SUBMIT_FAILED", "AE2 autocraft submission returned null");
            } catch (Throwable t) {
                LOG.debug("[oalgomind] AE2 requestAutocraft error: {}", t.toString());
                return new AutocraftOutcome(false, itemQuery, "ERROR", "AE2 autocraft error: " + t.getMessage());
            }
        }

        private Object findMatchingCraftableKey(String itemQuery) throws Throwable {
            if (mhCraftingGetCraftables1 == null && mhCraftingGetCraftables0 == null) {
                return null;
            }
            Object result = invokeGetCraftables();
            if (result instanceof Iterable<?> iterable) {
                for (Object key : iterable) {
                    if (!clsAEItemKey.isInstance(key)) {
                        continue;
                    }
                    ItemStack stack = (ItemStack) mhAeItemKeyToStack.invokeExact(key, 1);
                    if (stack != null && !stack.isEmpty() && matchesStackQuery(stack, itemQuery)) {
                        return key;
                    }
                }
            }
            return null;
        }
    }

    // =========================================================================
    // Reflection Backend 2: Refined Storage 2 (Zero Hard Dependency, MethodHandles)
    // =========================================================================

    private static final class Rs2ReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsProvider;
        private static Class<?> clsNetwork;
        private static Class<?> clsStorageComp;
        private static Class<?> clsAutocraftComp;
        private static Class<?> clsRsItemResource;
        private static Class<?> clsCancellationToken;
        private static Object actionExecute;
        private static Object actionSimulate;
        private static Object actorEmpty;
        private static Object cancellationTokenNone;

        private static MethodHandle mhProviderGetContainers; // (Object) -> Object
        private static MethodHandle mhNetworkGetComponent;   // (Object, Class) -> Object
        private static MethodHandle mhStorageGetAll;         // (Object) -> Object
        private static MethodHandle mhStorageExtract;        // (Object, Object, long, Object, Object) -> long
        private static MethodHandle mhStorageInsert;         // (Object, Object, long, Object, Object) -> long
        private static MethodHandle mhRsItemOfStack;         // (ItemStack) -> Object
        private static MethodHandle mhRsItemToStackLong;     // (Object, long) -> ItemStack
        private static MethodHandle mhRsItemToStackZero;     // (Object) -> ItemStack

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
                    Class<?> clsAction = Class.forName("com.refinedmods.refinedstorage.api.core.Action");
                    Class<?> clsActor = Class.forName("com.refinedmods.refinedstorage.api.storage.Actor");
                    clsCancellationToken = tryLoadClass("com.refinedmods.refinedstorage.api.autocrafting.calculation.CancellationToken");

                    mhProviderGetContainers = unreflectAdapted(
                            clsProvider.getMethod("getContainers"),
                            MethodType.methodType(Object.class, Object.class));
                    mhNetworkGetComponent = unreflectAdapted(
                            clsNetwork.getMethod("getComponent", Class.class),
                            MethodType.methodType(Object.class, Object.class, Class.class));
                    mhStorageGetAll = unreflectAdapted(
                            clsStorageComp.getMethod("getAll"),
                            MethodType.methodType(Object.class, Object.class));
                    mhStorageExtract = unreflectAdapted(
                            clsStorageComp.getMethod("extract", clsResourceKey, long.class, clsAction, clsActor),
                            MethodType.methodType(long.class, Object.class, Object.class, long.class, Object.class, Object.class));
                    mhStorageInsert = unreflectAdapted(
                            clsStorageComp.getMethod("insert", clsResourceKey, long.class, clsAction, clsActor),
                            MethodType.methodType(long.class, Object.class, Object.class, long.class, Object.class, Object.class));
                    mhRsItemOfStack = unreflectAdapted(
                            clsRsItemResource.getMethod("ofItemStack", ItemStack.class),
                            MethodType.methodType(Object.class, ItemStack.class));
                    try {
                        mhRsItemToStackLong = unreflectAdapted(
                                clsRsItemResource.getMethod("toItemStack", long.class),
                                MethodType.methodType(ItemStack.class, Object.class, long.class));
                    } catch (NoSuchMethodException ignored) {
                        mhRsItemToStackLong = null;
                    }
                    try {
                        mhRsItemToStackZero = unreflectAdapted(
                                clsRsItemResource.getMethod("toItemStack"),
                                MethodType.methodType(ItemStack.class, Object.class));
                    } catch (NoSuchMethodException ignored) {
                        mhRsItemToStackZero = null;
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
                Object storageComp = mhNetworkGetComponent.invokeExact(network, clsStorageComp);
                if (storageComp == null) {
                    return null;
                }
                Object autocraftComp = clsAutocraftComp != null
                        ? mhNetworkGetComponent.invokeExact(network, clsAutocraftComp)
                        : null;
                return new Rs2ReflectBackend(network, storageComp, autocraftComp);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 reflection probe failed at {}: {}", pos, t.toString());
                return null;
            }
        }

        private static Object extractNetwork(BlockEntity be) throws Throwable {
            ReflectClassMeta beMeta = REFLECT_META.get(be.getClass());
            if (beMeta.mhGetNetworkForItem0 != null) {
                Object directNet = beMeta.mhGetNetworkForItem0.invokeExact((Object) be);
                if (directNet != null && clsNetwork.isInstance(directNet)) {
                    return directNet;
                }
            }
            Object provider = null;
            if (clsProvider.isInstance(be)) {
                provider = be;
            } else if (beMeta.mhGetContainerProvider0 != null) {
                provider = beMeta.mhGetContainerProvider0.invokeExact((Object) be);
            }
            if (provider == null) {
                return null;
            }
            Object containers = mhProviderGetContainers.invokeExact(provider);
            if (containers instanceof Iterable<?> iterable) {
                for (Object container : iterable) {
                    if (container == null) {
                        continue;
                    }
                    MethodHandle mhNode = REFLECT_META.get(container.getClass()).mhGetNode0;
                    if (mhNode == null) {
                        continue;
                    }
                    Object node = mhNode.invokeExact(container);
                    if (node != null) {
                        MethodHandle mhNet = REFLECT_META.get(node.getClass()).mhGetNetwork0;
                        if (mhNet != null) {
                            Object net = mhNet.invokeExact(node);
                            if (net != null && clsNetwork.isInstance(net)) {
                                return net;
                            }
                        }
                    }
                }
            }
            return null;
        }

        private static ItemStack rsResourceToStack(Object resource, int count) throws Throwable {
            if (mhRsItemToStackLong != null) {
                ItemStack st = (ItemStack) mhRsItemToStackLong.invokeExact(resource, (long) count);
                return st == null ? ItemStack.EMPTY : st;
            }
            if (mhRsItemToStackZero != null) {
                ItemStack st = (ItemStack) mhRsItemToStackZero.invokeExact(resource);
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
                Object all = mhStorageGetAll.invokeExact(storageComp);
                if (all instanceof Iterable<?> iterable) {
                    Class<?> lastCls = null;
                    ReflectClassMeta raMeta = null;
                    for (Object resAmount : iterable) {
                        if (resAmount == null) {
                            continue;
                        }
                        Class<?> rc = resAmount.getClass();
                        if (rc != lastCls) {
                            lastCls = rc;
                            raMeta = REFLECT_META.get(rc);
                        }
                        if (raMeta.mhResource0 == null || raMeta.mhAmount0 == null) {
                            continue;
                        }
                        Object resource = raMeta.mhResource0.invokeExact(resAmount);
                        if (!clsRsItemResource.isInstance(resource)) {
                            continue;
                        }
                        long amt = (long) raMeta.mhAmount0.invokeExact(resAmount);
                        if (amt <= 0L) {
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
            try {
                Object all = mhStorageGetAll.invokeExact(storageComp);
                if (all instanceof Iterable<?> iterable) {
                    Class<?> lastCls = null;
                    ReflectClassMeta raMeta = null;
                    for (Object resAmount : iterable) {
                        if (resAmount == null) {
                            continue;
                        }
                        Class<?> rc = resAmount.getClass();
                        if (rc != lastCls) {
                            lastCls = rc;
                            raMeta = REFLECT_META.get(rc);
                        }
                        if (raMeta.mhResource0 == null || raMeta.mhAmount0 == null) {
                            continue;
                        }
                        Object resource = raMeta.mhResource0.invokeExact(resAmount);
                        if (!clsRsItemResource.isInstance(resource)) {
                            continue;
                        }
                        long amt = (long) raMeta.mhAmount0.invokeExact(resAmount);
                        if (amt <= 0L) {
                            continue;
                        }
                        ItemStack sample = rsResourceToStack(resource, 1);
                        if (!sample.isEmpty() && matchesStackQuery(sample, queryFilter)) {
                            total = safeAdd(total, (int) Math.min(Integer.MAX_VALUE, amt));
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 countMatching error: {}", t.toString());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            BatchNeed single = new BatchNeed(queryFilter, maxCount);
            return withdrawBatch(inv, List.of(single), movedByItem);
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            int totalMoved = 0;
            try {
                Object all = mhStorageGetAll.invokeExact(storageComp);
                if (!(all instanceof Iterable<?> iterable)) {
                    return 0;
                }
                List<Object> candidateResources = new ArrayList<>();
                List<ItemStack> candidateSamples = new ArrayList<>();
                Class<?> lastCls = null;
                ReflectClassMeta raMeta = null;
                for (Object resAmount : iterable) {
                    if (resAmount == null) {
                        continue;
                    }
                    Class<?> rc = resAmount.getClass();
                    if (rc != lastCls) {
                        lastCls = rc;
                        raMeta = REFLECT_META.get(rc);
                    }
                    if (raMeta.mhResource0 == null || raMeta.mhAmount0 == null) {
                        continue;
                    }
                    Object resource = raMeta.mhResource0.invokeExact(resAmount);
                    if (!clsRsItemResource.isInstance(resource)) {
                        continue;
                    }
                    long amt = (long) raMeta.mhAmount0.invokeExact(resAmount);
                    if (amt <= 0L) {
                        continue;
                    }
                    ItemStack sample = rsResourceToStack(resource, 1);
                    if (sample.isEmpty()) {
                        continue;
                    }
                    for (int k = 0, n = needs.size(); k < n; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining > 0 && matchesStackQuery(sample, need.query)) {
                            candidateResources.add(resource);
                            candidateSamples.add(sample);
                            break;
                        }
                    }
                }

                for (int i = 0, cSize = candidateResources.size(); i < cSize; i++) {
                    Object resource = candidateResources.get(i);
                    ItemStack sample = candidateSamples.get(i);
                    String id = itemIdOf(sample);
                    int maxStack = Math.max(1, sample.getMaxStackSize());
                    for (int k = 0, n = needs.size(); k < n; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining <= 0 || !matchesStackQuery(sample, need.query)) {
                            continue;
                        }
                        int space = computeInventorySpaceFor(inv, sample, need.remaining);
                        if (space <= 0) {
                            continue;
                        }
                        long sim = (long) mhStorageExtract.invokeExact(
                                storageComp, resource, (long) space, actionSimulate, actorEmpty);
                        if (sim <= 0L) {
                            continue;
                        }
                        long extracted = (long) mhStorageExtract.invokeExact(
                                storageComp, resource, sim, actionExecute, actorEmpty);
                        if (extracted <= 0L) {
                            continue;
                        }
                        int left = (int) extracted;
                        int acceptedTotal = 0;
                        while (left > 0) {
                            int chunk = Math.min(left, maxStack);
                            ItemStack stack = rsResourceToStack(resource, chunk);
                            ItemStack leftover = inv.addItem(stack);
                            acceptedTotal += (chunk - leftover.getCount());
                            if (!leftover.isEmpty()) {
                                Object backRes = mhRsItemOfStack.invokeExact(leftover);
                                if (backRes != null) {
                                    long ignoredBack = (long) mhStorageInsert.invokeExact(
                                            storageComp, backRes, (long) leftover.getCount(),
                                            actionExecute, actorEmpty);
                                }
                                break;
                            }
                            left -= chunk;
                        }
                        if (acceptedTotal > 0) {
                            need.remaining -= acceptedTotal;
                            need.moved += acceptedTotal;
                            totalMoved += acceptedTotal;
                            if (!id.isEmpty()) {
                                movedByItem.merge(id, acceptedTotal, CompanionStorageNetworkBridge::safeAdd);
                            }
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 withdraw error: {}", t.toString());
            }
            return totalMoved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
            try {
                Object res = mhRsItemOfStack.invokeExact(stack);
                if (res == null) {
                    return 0;
                }
                long inserted = (long) mhStorageInsert.invokeExact(
                        storageComp, res, (long) stack.getCount(), actionExecute, actorEmpty);
                return (int) Math.min(stack.getCount(), Math.max(0L, inserted));
            } catch (Throwable t) {
                LOG.debug("[oalgomind] RS2 deposit error: {}", t.toString());
                return 0;
            }
        }

        @Override
        public Set<String> getAutocraftableItems() {
            Set<String> out = new LinkedHashSet<>();
            if (autocraftComp == null) {
                return out;
            }
            try {
                MethodHandle mhOutputs = REFLECT_META.get(autocraftComp.getClass()).mhGetOutputs0;
                Object outputs = mhOutputs != null ? mhOutputs.invokeExact(autocraftComp) : null;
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
                ReflectClassMeta acMeta = REFLECT_META.get(autocraftComp.getClass());
                Object targetRes = null;
                String resolvedId = itemQuery;
                Object outputs = acMeta.mhGetOutputs0 != null ? acMeta.mhGetOutputs0.invokeExact(autocraftComp) : null;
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

                if (acMeta.mhStartTask != null && acMeta.startTaskParamTypes != null) {
                    Class<?>[] pts = acMeta.startTaskParamTypes;
                    Object[] invokeArgs = new Object[pts.length + 1];
                    invokeArgs[0] = autocraftComp;
                    for (int i = 0; i < pts.length; i++) {
                        Class<?> pt = pts[i];
                        if (pt.isInstance(targetRes)) {
                            invokeArgs[i + 1] = targetRes;
                        } else if (pt == long.class || pt == Long.class) {
                            invokeArgs[i + 1] = (long) count;
                        } else if (pt.isInstance(actorEmpty)) {
                            invokeArgs[i + 1] = actorEmpty;
                        } else if (pt == boolean.class || pt == Boolean.class) {
                            invokeArgs[i + 1] = Boolean.FALSE;
                        } else if (clsCancellationToken != null && pt.isAssignableFrom(clsCancellationToken)) {
                            invokeArgs[i + 1] = cancellationTokenNone;
                        } else {
                            invokeArgs[i + 1] = null;
                        }
                    }
                    Object res = acMeta.mhStartTask.invokeWithArguments(invokeArgs);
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
    // Reflection Backend 3: Simple Storage Network (ClassValue MethodHandles)
    // =========================================================================

    private static final class SsnReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;

        private static Class<?> clsTileMain;
        private static Class<?> clsTileConnectable;
        private static Class<?> clsItemStackMatcherDefault;

        private final Object masterTile;
        private final ReflectClassMeta masterMeta;

        private SsnReflectBackend(Object masterTile) {
            this.masterTile = masterTile;
            this.masterMeta = REFLECT_META.get(masterTile.getClass());
        }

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
                    MethodHandle mhGetMain = REFLECT_META.get(be.getClass()).mhGetMain0;
                    Object dimPos = mhGetMain != null ? mhGetMain.invokeExact((Object) be) : null;
                    if (dimPos != null) {
                        MethodHandle mhPos = REFLECT_META.get(dimPos.getClass()).mhGetBlockPos0;
                        Object p = mhPos != null ? mhPos.invokeExact(dimPos) : null;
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

        private Object fetchNetworkStacks() throws Throwable {
            if (masterMeta.mhGetNetwork0 != null) {
                Object netModule = masterMeta.mhGetNetwork0.invokeExact(masterTile);
                if (netModule != null) {
                    MethodHandle mhNetStacks = REFLECT_META.get(netModule.getClass()).mhGetStacks0;
                    if (mhNetStacks != null) {
                        Object stacks = mhNetStacks.invokeExact(netModule);
                        if (stacks != null) {
                            return stacks;
                        }
                    }
                }
            }
            return masterMeta.mhGetStacks0 != null ? masterMeta.mhGetStacks0.invokeExact(masterTile) : null;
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
            try {
                Object stacksObj = fetchNetworkStacks();
                if (stacksObj instanceof Iterable<?> iterable) {
                    for (Object o : iterable) {
                        if (o instanceof ItemStack st && !st.isEmpty() && matchesStackQuery(st, queryFilter)) {
                            total = safeAdd(total, st.getCount());
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN countMatching error: {}", t.toString());
            }
            return total;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            BatchNeed single = new BatchNeed(queryFilter, maxCount);
            return withdrawBatch(inv, List.of(single), movedByItem);
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            int totalMoved = 0;
            try {
                if (masterMeta.mhSsnRequest == null || masterMeta.ssnRequestParamTypes == null) {
                    return 0;
                }
                Object stacksObj = fetchNetworkStacks();
                if (!(stacksObj instanceof Iterable<?> iterable)) {
                    return 0;
                }
                List<ItemStack> matching = new ArrayList<>();
                for (Object o : iterable) {
                    if (!(o instanceof ItemStack st) || st.isEmpty()) {
                        continue;
                    }
                    for (int k = 0, n = needs.size(); k < n; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining > 0 && matchesStackQuery(st, need.query)) {
                            matching.add(st.copy());
                            break;
                        }
                    }
                }

                Class<?>[] pts = masterMeta.ssnRequestParamTypes;
                for (ItemStack candidate : matching) {
                    int available = candidate.getCount();
                    for (int k = 0, n = needs.size(); k < n && available > 0; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining <= 0 || !matchesStackQuery(candidate, need.query)) {
                            continue;
                        }
                        int want = Math.min(need.remaining,
                                Math.min(available, computeInventorySpaceFor(inv, candidate, need.remaining)));
                        if (want <= 0) {
                            continue;
                        }
                        Object matcher = tryBuildSsnMatcher(pts[0], candidate);
                        if (matcher == null) {
                            continue;
                        }
                        Object[] invokeArgs = new Object[pts.length + 1];
                        invokeArgs[0] = masterTile;
                        invokeArgs[1] = matcher;
                        if (pts.length > 1) {
                            invokeArgs[2] = want;
                        }
                        if (pts.length > 2) {
                            invokeArgs[3] = Boolean.FALSE;
                        }
                        Object extractedObj = masterMeta.mhSsnRequest.invokeWithArguments(invokeArgs);
                        if (extractedObj instanceof ItemStack extracted && !extracted.isEmpty()) {
                            String id = itemIdOf(extracted);
                            int got = extracted.getCount();
                            ItemStack leftover = inv.addItem(extracted);
                            int accepted = got - leftover.getCount();
                            if (accepted > 0) {
                                available -= accepted;
                                need.remaining -= accepted;
                                need.moved += accepted;
                                totalMoved += accepted;
                                if (!id.isEmpty()) {
                                    movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                                }
                            }
                            if (!leftover.isEmpty()) {
                                insertBackLeftover(leftover);
                            }
                        }
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN withdraw error: {}", t.toString());
            }
            return totalMoved;
        }

        private void insertBackLeftover(ItemStack leftover) throws Throwable {
            if (masterMeta.mhSsnInsertStack2 != null) {
                Object ignoredRes = masterMeta.mhSsnInsertStack2.invokeExact(masterTile, leftover, false);
            } else if (masterMeta.mhSsnInsertStack1 != null) {
                Object ignoredRes = masterMeta.mhSsnInsertStack1.invokeExact(masterTile, leftover);
            }
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            if (masterMeta.mhSsnInsertStack2 == null && masterMeta.mhSsnInsertStack1 == null) {
                return 0;
            }
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            if (masterMeta.mhSsnInsertStack2 == null && masterMeta.mhSsnInsertStack1 == null) {
                return 0;
            }
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
            try {
                int before = stack.getCount();
                Object res = masterMeta.mhSsnInsertStack2 != null
                        ? masterMeta.mhSsnInsertStack2.invokeExact(masterTile, stack.copy(), false)
                        : masterMeta.mhSsnInsertStack1.invokeExact(masterTile, stack.copy());
                int leftoverCount = (res instanceof Number n) ? n.intValue() : before;
                return Math.max(0, before - leftoverCount);
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SSN deposit error: {}", t.toString());
                return 0;
            }
        }

        private static Object tryBuildSsnMatcher(Class<?> paramType, ItemStack stack) {
            if (paramType.isInstance(stack)) {
                return stack;
            }
            Class<?> target = (clsItemStackMatcherDefault != null && paramType.isAssignableFrom(clsItemStackMatcherDefault))
                    ? clsItemStackMatcherDefault
                    : paramType;
            return SSN_MATCHER_FACTORY_CACHE.get(target).create(stack);
        }
    }

    private static final class SsnMatcherFactory {
        private final MethodHandle mhCtor1; // (ItemStack) -> Object
        private final MethodHandle mhCtor3; // (ItemStack, boolean, boolean) -> Object

        private SsnMatcherFactory(MethodHandle mhCtor1, MethodHandle mhCtor3) {
            this.mhCtor1 = mhCtor1;
            this.mhCtor3 = mhCtor3;
        }

        static SsnMatcherFactory resolve(Class<?> cls) {
            MethodHandle h1 = null;
            MethodHandle h3 = null;
            try {
                Constructor<?> c1 = cls.getConstructor(ItemStack.class);
                h1 = PUBLIC_LOOKUP.unreflectConstructor(c1)
                        .asType(MethodType.methodType(Object.class, ItemStack.class));
            } catch (Throwable ignored) {
            }
            if (h1 == null) {
                try {
                    Constructor<?> c3 = cls.getConstructor(ItemStack.class, boolean.class, boolean.class);
                    h3 = PUBLIC_LOOKUP.unreflectConstructor(c3)
                            .asType(MethodType.methodType(Object.class, ItemStack.class, boolean.class, boolean.class));
                } catch (Throwable ignored) {
                }
            }
            return new SsnMatcherFactory(h1, h3);
        }

        Object create(ItemStack stack) {
            try {
                if (mhCtor1 != null) {
                    return mhCtor1.invokeExact(stack);
                }
                if (mhCtor3 != null) {
                    return mhCtor3.invokeExact(stack, false, true);
                }
            } catch (Throwable ignored) {
            }
            return null;
        }
    }

    // =========================================================================
    // Reflection Backend 4: Sophisticated Storage Fallback (ClassValue MethodHandles)
    // =========================================================================

    private static final class SophisticatedReflectBackend implements StorageAdapter {
        private final Object handler;
        private final ReflectClassMeta handlerMeta;

        private SophisticatedReflectBackend(Object handler, ReflectClassMeta handlerMeta) {
            this.handler = handler;
            this.handlerMeta = handlerMeta;
        }

        @SuppressWarnings("unchecked")
        static StorageAdapter tryCreate(BlockEntity be) {
            if (be == null) {
                return null;
            }
            ReflectClassMeta beMeta = REFLECT_META.get(be.getClass());
            if (!beMeta.isSophisticatedStorage && beMeta.mhGetStorageWrapper0 == null) {
                return null;
            }
            try {
                Object invHandler = null;
                if (beMeta.mhGetStorageWrapper0 != null) {
                    Object wrapper = beMeta.mhGetStorageWrapper0.invokeExact((Object) be);
                    if (wrapper != null) {
                        MethodHandle mhInv = REFLECT_META.get(wrapper.getClass()).mhGetInventoryHandler0;
                        if (mhInv != null) {
                            invHandler = mhInv.invokeExact(wrapper);
                        }
                    }
                } else if (beMeta.mhGetInventoryHandler0 != null) {
                    invHandler = beMeta.mhGetInventoryHandler0.invokeExact((Object) be);
                }
                if (invHandler == null) {
                    return null;
                }
                if (invHandler instanceof ResourceHandler<?> rh) {
                    return new NeoForgeCapabilityAdapter((ResourceHandler<ItemResource>) rh);
                }
                ReflectClassMeta hm = REFLECT_META.get(invHandler.getClass());
                if (hm.mhGetSlots0 != null && hm.mhGetStackInSlot1 != null) {
                    return new SophisticatedReflectBackend(invHandler, hm);
                }
            } catch (Throwable ignored) {
            }
            return null;
        }

        @Override
        public String backendName() {
            return BACKEND_SOPHISTICATED_STORAGE;
        }

        @Override
        public Map<String, StockEntry> listStock(String queryFilter, int maxUnique) {
            Map<String, Integer> counts = new LinkedHashMap<>();
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                for (int i = 0; i < slots; i++) {
                    ItemStack st = (ItemStack) handlerMeta.mhGetStackInSlot1.invokeExact(handler, i);
                    if (st == null || st.isEmpty() || !matchesStackQuery(st, queryFilter)) {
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
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SophisticatedStorage listStock error: {}", t.toString());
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
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                for (int i = 0; i < slots; i++) {
                    ItemStack st = (ItemStack) handlerMeta.mhGetStackInSlot1.invokeExact(handler, i);
                    if (st != null && !st.isEmpty() && matchesStackQuery(st, queryFilter)) {
                        total = safeAdd(total, st.getCount());
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SophisticatedStorage countMatching error: {}", t.toString());
            }
            return total;
        }

        @Override
        public boolean containsAnyItemId(Set<String> itemIds) {
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                for (int i = 0; i < slots; i++) {
                    ItemStack st = (ItemStack) handlerMeta.mhGetStackInSlot1.invokeExact(handler, i);
                    if (st != null && !st.isEmpty() && itemIds.contains(itemIdOf(st))) {
                        return true;
                    }
                }
            } catch (Throwable ignored) {
            }
            return false;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            BatchNeed single = new BatchNeed(queryFilter, maxCount);
            return withdrawBatch(inv, List.of(single), movedByItem);
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            if (handlerMeta.mhExtractItem3 == null) {
                return 0;
            }
            int totalMoved = 0;
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                for (int i = 0; i < slots; i++) {
                    ItemStack st = (ItemStack) handlerMeta.mhGetStackInSlot1.invokeExact(handler, i);
                    if (st == null || st.isEmpty()) {
                        continue;
                    }
                    int available = st.getCount();
                    boolean anyOpen = false;
                    for (int k = 0, n = needs.size(); k < n && available > 0; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining <= 0) {
                            continue;
                        }
                        anyOpen = true;
                        if (!matchesStackQuery(st, need.query)) {
                            continue;
                        }
                        int want = Math.min(need.remaining,
                                Math.min(available, computeInventorySpaceFor(inv, st, need.remaining)));
                        if (want <= 0) {
                            continue;
                        }
                        ItemStack extracted = (ItemStack) handlerMeta.mhExtractItem3.invokeExact(handler, i, want, false);
                        if (extracted != null && !extracted.isEmpty()) {
                            String id = itemIdOf(extracted);
                            int got = extracted.getCount();
                            ItemStack leftover = inv.addItem(extracted);
                            int accepted = got - leftover.getCount();
                            if (accepted > 0) {
                                available -= accepted;
                                need.remaining -= accepted;
                                need.moved += accepted;
                                totalMoved += accepted;
                                if (!id.isEmpty()) {
                                    movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                                }
                            }
                            if (!leftover.isEmpty() && handlerMeta.mhInsertItem3 != null) {
                                ItemStack ignoredBack = (ItemStack) handlerMeta.mhInsertItem3.invokeExact(handler, i, leftover, false);
                            }
                        }
                    }
                    if (!anyOpen) {
                        break;
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SophisticatedStorage withdraw error: {}", t.toString());
            }
            return totalMoved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            if (handlerMeta.mhInsertItem3 == null) {
                return 0;
            }
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            if (handlerMeta.mhInsertItem3 == null) {
                return 0;
            }
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                ItemStack rem = stack.copy();
                int before = rem.getCount();
                for (int i = 0; i < slots && !rem.isEmpty(); i++) {
                    ItemStack next = (ItemStack) handlerMeta.mhInsertItem3.invokeExact(handler, i, rem, false);
                    rem = next == null ? ItemStack.EMPTY : next;
                }
                return Math.max(0, before - rem.getCount());
            } catch (Throwable t) {
                LOG.debug("[oalgomind] SophisticatedStorage deposit error: {}", t.toString());
                return 0;
            }
        }

        @Override
        public boolean hasSpaceHint() {
            try {
                int slots = (int) handlerMeta.mhGetSlots0.invokeExact(handler);
                for (int i = 0; i < slots; i++) {
                    ItemStack st = (ItemStack) handlerMeta.mhGetStackInSlot1.invokeExact(handler, i);
                    if (st == null || st.isEmpty()) {
                        return true;
                    }
                    int limit = handlerMeta.mhGetSlotLimit1 != null
                            ? (int) handlerMeta.mhGetSlotLimit1.invokeExact(handler, i)
                            : st.getMaxStackSize();
                    if (st.getCount() < limit) {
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
    // Reflection Backend 5: Storage Drawers Fallback (ClassValue MethodHandles)
    // =========================================================================

    private static final class StorageDrawersReflectBackend implements StorageAdapter {
        private static volatile boolean initialized = false;
        private static volatile boolean available = false;
        private static Class<?> clsDrawerGroup;

        private final Object group;
        private final ReflectClassMeta groupMeta;

        private StorageDrawersReflectBackend(Object group) {
            this.group = group;
            this.groupMeta = REFLECT_META.get(group.getClass());
        }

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
                MethodHandle mhGetGroup = REFLECT_META.get(be.getClass()).mhGetGroup0;
                if (mhGetGroup != null) {
                    Object group = mhGetGroup.invokeExact((Object) be);
                    if (group != null && clsDrawerGroup.isInstance(group)) {
                        return new StorageDrawersReflectBackend(group);
                    }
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
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return Map.of();
            }
            try {
                int count = (int) groupMeta.mhGetDrawerCount0.invokeExact(group);
                Class<?> lastDrawerCls = null;
                ReflectClassMeta dm = null;
                for (int i = 0; i < count; i++) {
                    Object drawer = groupMeta.mhGetDrawer1.invokeExact(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Class<?> dc = drawer.getClass();
                    if (dc != lastDrawerCls) {
                        lastDrawerCls = dc;
                        dm = REFLECT_META.get(dc);
                    }
                    if (dm.mhGetStoredItemPrototype0 == null || dm.mhGetStoredItemCount0 == null) {
                        continue;
                    }
                    Object proto = dm.mhGetStoredItemPrototype0.invokeExact(drawer);
                    int stored = (int) dm.mhGetStoredItemCount0.invokeExact(drawer);
                    if (proto instanceof ItemStack st && !st.isEmpty() && stored > 0
                            && matchesStackQuery(st, queryFilter)) {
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
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return 0;
            }
            int total = 0;
            try {
                int count = (int) groupMeta.mhGetDrawerCount0.invokeExact(group);
                Class<?> lastDrawerCls = null;
                ReflectClassMeta dm = null;
                for (int i = 0; i < count; i++) {
                    Object drawer = groupMeta.mhGetDrawer1.invokeExact(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Class<?> dc = drawer.getClass();
                    if (dc != lastDrawerCls) {
                        lastDrawerCls = dc;
                        dm = REFLECT_META.get(dc);
                    }
                    if (dm.mhGetStoredItemPrototype0 == null || dm.mhGetStoredItemCount0 == null) {
                        continue;
                    }
                    Object proto = dm.mhGetStoredItemPrototype0.invokeExact(drawer);
                    int stored = (int) dm.mhGetStoredItemCount0.invokeExact(drawer);
                    if (proto instanceof ItemStack st && !st.isEmpty() && stored > 0
                            && matchesStackQuery(st, queryFilter)) {
                        total = safeAdd(total, stored);
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] StorageDrawers countMatching error: {}", t.toString());
            }
            return total;
        }

        @Override
        public boolean containsAnyItemId(Set<String> itemIds) {
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return false;
            }
            try {
                int count = (int) groupMeta.mhGetDrawerCount0.invokeExact(group);
                for (int i = 0; i < count; i++) {
                    Object drawer = groupMeta.mhGetDrawer1.invokeExact(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    ReflectClassMeta dm = REFLECT_META.get(drawer.getClass());
                    if (dm.mhGetStoredItemPrototype0 == null || dm.mhGetStoredItemCount0 == null) {
                        continue;
                    }
                    int stored = (int) dm.mhGetStoredItemCount0.invokeExact(drawer);
                    if (stored <= 0) {
                        continue;
                    }
                    Object proto = dm.mhGetStoredItemPrototype0.invokeExact(drawer);
                    if (proto instanceof ItemStack st && !st.isEmpty() && itemIds.contains(itemIdOf(st))) {
                        return true;
                    }
                }
            } catch (Throwable ignored) {
            }
            return false;
        }

        @Override
        public int withdraw(CompanionInventory inv, String queryFilter, int maxCount, Map<String, Integer> movedByItem) {
            BatchNeed single = new BatchNeed(queryFilter, maxCount);
            return withdrawBatch(inv, List.of(single), movedByItem);
        }

        @Override
        public int withdrawBatch(CompanionInventory inv, List<BatchNeed> needs, Map<String, Integer> movedByItem) {
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return 0;
            }
            int totalMoved = 0;
            try {
                int count = (int) groupMeta.mhGetDrawerCount0.invokeExact(group);
                Class<?> lastDrawerCls = null;
                ReflectClassMeta dm = null;
                for (int i = 0; i < count; i++) {
                    Object drawer = groupMeta.mhGetDrawer1.invokeExact(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Class<?> dc = drawer.getClass();
                    if (dc != lastDrawerCls) {
                        lastDrawerCls = dc;
                        dm = REFLECT_META.get(dc);
                    }
                    if (dm.mhGetStoredItemPrototype0 == null || dm.mhGetStoredItemCount0 == null
                            || dm.mhSetStoredItemCount1 == null) {
                        continue;
                    }
                    Object protoObj = dm.mhGetStoredItemPrototype0.invokeExact(drawer);
                    int stored = (int) dm.mhGetStoredItemCount0.invokeExact(drawer);
                    if (!(protoObj instanceof ItemStack proto) || proto.isEmpty() || stored <= 0) {
                        continue;
                    }
                    String id = itemIdOf(proto);
                    int maxStack = Math.max(1, proto.getMaxStackSize());
                    boolean anyOpen = false;
                    for (int k = 0, n = needs.size(); k < n && stored > 0; k++) {
                        BatchNeed need = needs.get(k);
                        if (need.remaining <= 0) {
                            continue;
                        }
                        anyOpen = true;
                        if (!matchesStackQuery(proto, need.query)) {
                            continue;
                        }
                        int want = Math.min(need.remaining,
                                Math.min(stored, computeInventorySpaceFor(inv, proto, need.remaining)));
                        if (want <= 0) {
                            continue;
                        }
                        int left = want;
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
                            stored -= accepted;
                            dm.mhSetStoredItemCount1.invokeExact(drawer, stored);
                            need.remaining -= accepted;
                            need.moved += accepted;
                            totalMoved += accepted;
                            if (!id.isEmpty()) {
                                movedByItem.merge(id, accepted, CompanionStorageNetworkBridge::safeAdd);
                            }
                        }
                    }
                    if (!anyOpen) {
                        break;
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] StorageDrawers withdraw error: {}", t.toString());
            }
            return totalMoved;
        }

        @Override
        public int deposit(CompanionInventory inv, String filter, Map<String, Integer> movedByItem) {
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return 0;
            }
            return depositMatchingSlots(inv, filter, movedByItem, this::insertStack);
        }

        @Override
        public int depositBatch(CompanionInventory inv, List<String> filters, Map<String, Integer> movedByItem) {
            if (groupMeta.mhGetDrawerCount0 == null || groupMeta.mhGetDrawer1 == null) {
                return 0;
            }
            return depositMatchingBatchSlots(inv, filters, movedByItem, this::insertStack);
        }

        private int insertStack(ItemStack stack) {
            int remaining = stack.getCount();
            int totalInserted = 0;
            try {
                int count = (int) groupMeta.mhGetDrawerCount0.invokeExact(group);
                Class<?> lastDrawerCls = null;
                ReflectClassMeta dm = null;
                for (int i = 0; i < count && remaining > 0; i++) {
                    Object drawer = groupMeta.mhGetDrawer1.invokeExact(group, i);
                    if (drawer == null) {
                        continue;
                    }
                    Class<?> dc = drawer.getClass();
                    if (dc != lastDrawerCls) {
                        lastDrawerCls = dc;
                        dm = REFLECT_META.get(dc);
                    }
                    if (dm.mhGetStoredItemPrototype0 == null || dm.mhGetStoredItemCount0 == null
                            || dm.mhGetMaxCapacity0 == null || dm.mhSetStoredItemCount1 == null) {
                        continue;
                    }
                    Object protoObj = dm.mhGetStoredItemPrototype0.invokeExact(drawer);
                    int stored = (int) dm.mhGetStoredItemCount0.invokeExact(drawer);
                    int maxCap = (int) dm.mhGetMaxCapacity0.invokeExact(drawer);
                    if (protoObj instanceof ItemStack proto && !proto.isEmpty()
                            && ItemStack.isSameItemSameComponents(proto, stack) && maxCap > stored) {
                        int ins = Math.min(remaining, maxCap - stored);
                        dm.mhSetStoredItemCount1.invokeExact(drawer, stored + ins);
                        remaining -= ins;
                        totalInserted += ins;
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] StorageDrawers deposit error: {}", t.toString());
            }
            return totalInserted;
        }
    }

    // =========================================================================
    // ClassValue Cached MethodHandle Metadata (Resolved Once Per Runtime Class)
    // =========================================================================

    /**
     * Per-class immutable bundle of pre-resolved {@link MethodHandle}s across AE2, RS2, SSN,
     * Sophisticated Storage, and Storage Drawers. Computed once per runtime {@link Class} via
     * {@link #REFLECT_META} ({@link ClassValue}). Package-private for unit testing.
     */
    static final class ReflectClassMeta {
        // AE2 dynamic handles
        final MethodHandle mhGetGridNode0;
        final MethodHandle mhGetMainNode0;
        final MethodHandle mhGetGrid0;
        final MethodHandle mhGetKey0;
        final MethodHandle mhGetLongValue0;
        final MethodHandle mhSimulation0;
        final MethodHandle mhSuccessful0;
        final MethodHandle mhErrorCode0;
        final boolean isAe2CraftingTerminalPart;

        // RS2 dynamic handles
        final MethodHandle mhGetNetworkForItem0;
        final MethodHandle mhGetContainerProvider0;
        final MethodHandle mhGetNode0;
        final MethodHandle mhGetNetwork0;
        final MethodHandle mhResource0;
        final MethodHandle mhAmount0;
        final MethodHandle mhGetOutputs0;
        final MethodHandle mhStartTask;
        final Class<?>[] startTaskParamTypes;

        // SSN dynamic handles
        final MethodHandle mhGetMain0;
        final MethodHandle mhGetBlockPos0;
        final MethodHandle mhGetStacks0;
        final MethodHandle mhSsnRequest;
        final Class<?>[] ssnRequestParamTypes;
        final MethodHandle mhSsnInsertStack2;
        final MethodHandle mhSsnInsertStack1;

        // Sophisticated Storage dynamic handles
        final boolean isSophisticatedStorage;
        final MethodHandle mhGetStorageWrapper0;
        final MethodHandle mhGetInventoryHandler0;
        final MethodHandle mhGetSlots0;
        final MethodHandle mhGetStackInSlot1;
        final MethodHandle mhExtractItem3;
        final MethodHandle mhInsertItem3;
        final MethodHandle mhGetSlotLimit1;

        // Storage Drawers dynamic handles
        final MethodHandle mhGetGroup0;
        final MethodHandle mhGetDrawerCount0;
        final MethodHandle mhGetDrawer1;
        final MethodHandle mhGetStoredItemPrototype0;
        final MethodHandle mhGetStoredItemCount0;
        final MethodHandle mhGetMaxCapacity0;
        final MethodHandle mhSetStoredItemCount1;

        private ReflectClassMeta(
                MethodHandle mhGetGridNode0, MethodHandle mhGetMainNode0, MethodHandle mhGetGrid0,
                MethodHandle mhGetKey0, MethodHandle mhGetLongValue0, MethodHandle mhSimulation0,
                MethodHandle mhSuccessful0, MethodHandle mhErrorCode0, boolean isAe2CraftingTerminalPart,
                MethodHandle mhGetNetworkForItem0, MethodHandle mhGetContainerProvider0,
                MethodHandle mhGetNode0, MethodHandle mhGetNetwork0, MethodHandle mhResource0,
                MethodHandle mhAmount0, MethodHandle mhGetOutputs0,
                MethodHandle mhStartTask, Class<?>[] startTaskParamTypes,
                MethodHandle mhGetMain0, MethodHandle mhGetBlockPos0, MethodHandle mhGetStacks0,
                MethodHandle mhSsnRequest, Class<?>[] ssnRequestParamTypes,
                MethodHandle mhSsnInsertStack2, MethodHandle mhSsnInsertStack1,
                boolean isSophisticatedStorage, MethodHandle mhGetStorageWrapper0,
                MethodHandle mhGetInventoryHandler0, MethodHandle mhGetSlots0,
                MethodHandle mhGetStackInSlot1, MethodHandle mhExtractItem3,
                MethodHandle mhInsertItem3, MethodHandle mhGetSlotLimit1,
                MethodHandle mhGetGroup0, MethodHandle mhGetDrawerCount0, MethodHandle mhGetDrawer1,
                MethodHandle mhGetStoredItemPrototype0, MethodHandle mhGetStoredItemCount0,
                MethodHandle mhGetMaxCapacity0, MethodHandle mhSetStoredItemCount1
        ) {
            this.mhGetGridNode0 = mhGetGridNode0;
            this.mhGetMainNode0 = mhGetMainNode0;
            this.mhGetGrid0 = mhGetGrid0;
            this.mhGetKey0 = mhGetKey0;
            this.mhGetLongValue0 = mhGetLongValue0;
            this.mhSimulation0 = mhSimulation0;
            this.mhSuccessful0 = mhSuccessful0;
            this.mhErrorCode0 = mhErrorCode0;
            this.isAe2CraftingTerminalPart = isAe2CraftingTerminalPart;
            this.mhGetNetworkForItem0 = mhGetNetworkForItem0;
            this.mhGetContainerProvider0 = mhGetContainerProvider0;
            this.mhGetNode0 = mhGetNode0;
            this.mhGetNetwork0 = mhGetNetwork0;
            this.mhResource0 = mhResource0;
            this.mhAmount0 = mhAmount0;
            this.mhGetOutputs0 = mhGetOutputs0;
            this.mhStartTask = mhStartTask;
            this.startTaskParamTypes = startTaskParamTypes;
            this.mhGetMain0 = mhGetMain0;
            this.mhGetBlockPos0 = mhGetBlockPos0;
            this.mhGetStacks0 = mhGetStacks0;
            this.mhSsnRequest = mhSsnRequest;
            this.ssnRequestParamTypes = ssnRequestParamTypes;
            this.mhSsnInsertStack2 = mhSsnInsertStack2;
            this.mhSsnInsertStack1 = mhSsnInsertStack1;
            this.isSophisticatedStorage = isSophisticatedStorage;
            this.mhGetStorageWrapper0 = mhGetStorageWrapper0;
            this.mhGetInventoryHandler0 = mhGetInventoryHandler0;
            this.mhGetSlots0 = mhGetSlots0;
            this.mhGetStackInSlot1 = mhGetStackInSlot1;
            this.mhExtractItem3 = mhExtractItem3;
            this.mhInsertItem3 = mhInsertItem3;
            this.mhGetSlotLimit1 = mhGetSlotLimit1;
            this.mhGetGroup0 = mhGetGroup0;
            this.mhGetDrawerCount0 = mhGetDrawerCount0;
            this.mhGetDrawer1 = mhGetDrawer1;
            this.mhGetStoredItemPrototype0 = mhGetStoredItemPrototype0;
            this.mhGetStoredItemCount0 = mhGetStoredItemCount0;
            this.mhGetMaxCapacity0 = mhGetMaxCapacity0;
            this.mhSetStoredItemCount1 = mhSetStoredItemCount1;
        }

        static ReflectClassMeta analyze(Class<?> cls) {
            String fullName = cls.getName();
            String simpleName = cls.getSimpleName();
            boolean isAe2CraftingTerm = containsLower(simpleName, 0, simpleName.length(), "craftingterminal");
            boolean isSoph = fullName.startsWith("net.p3pp3rf1y.sophisticated");

            MethodType obj0 = MethodType.methodType(Object.class, Object.class);
            MethodType long0 = MethodType.methodType(long.class, Object.class);
            MethodType int0 = MethodType.methodType(int.class, Object.class);
            MethodType bool0 = MethodType.methodType(boolean.class, Object.class);
            MethodType objInt1 = MethodType.methodType(Object.class, Object.class, int.class);
            MethodType voidInt1 = MethodType.methodType(void.class, Object.class, int.class);
            MethodType intInt1 = MethodType.methodType(int.class, Object.class, int.class);
            MethodType stackInt1 = MethodType.methodType(ItemStack.class, Object.class, int.class);
            MethodType extract3 = MethodType.methodType(ItemStack.class, Object.class, int.class, int.class, boolean.class);
            MethodType insert3 = MethodType.methodType(ItemStack.class, Object.class, int.class, ItemStack.class, boolean.class);

            MethodHandle mhGetGridNode0 = resolveExactHandle(cls, "getGridNode", obj0);
            MethodHandle mhGetMainNode0 = resolveExactHandle(cls, "getMainNode", obj0);
            MethodHandle mhGetGrid0 = resolveExactHandle(cls, "getGrid", obj0);
            MethodHandle mhGetKey0 = resolveExactHandle(cls, "getKey", obj0);
            MethodHandle mhGetLongValue0 = resolveNumericLongHandle(cls, "getLongValue", long0);
            MethodHandle mhSimulation0 = resolveBooleanHandle(cls, "simulation", bool0);
            MethodHandle mhSuccessful0 = resolveBooleanHandle(cls, "successful", bool0);
            MethodHandle mhErrorCode0 = resolveExactHandle(cls, "errorCode", obj0);

            MethodHandle mhGetNetworkForItem0 = resolveExactHandle(cls, "getNetworkForItem", obj0);
            MethodHandle mhGetContainerProvider0 = resolveExactHandle(cls, "getContainerProvider", obj0);
            MethodHandle mhGetNode0 = resolveExactHandle(cls, "getNode", obj0);
            MethodHandle mhGetNetwork0 = resolveExactHandle(cls, "getNetwork", obj0);
            MethodHandle mhResource0 = resolveExactHandle(cls, "resource", obj0);
            MethodHandle mhAmount0 = resolveNumericLongHandle(cls, "amount", long0);
            MethodHandle mhGetOutputs0 = resolveExactHandle(cls, "getOutputs", obj0);

            Method startTaskMethod = findAccessibleMethodByName(cls, "startTask", 5);
            if (startTaskMethod == null) {
                startTaskMethod = findAccessibleMethodByName(cls, "startTask", -1);
            }
            MethodHandle mhStartTask = startTaskMethod != null ? unreflectRaw(startTaskMethod) : null;
            Class<?>[] startTaskParams = startTaskMethod != null ? startTaskMethod.getParameterTypes() : null;

            MethodHandle mhGetMain0 = resolveExactHandle(cls, "getMain", obj0);
            MethodHandle mhGetBlockPos0 = resolveExactHandle(cls, "getBlockPos", obj0);
            MethodHandle mhGetStacks0 = resolveExactHandle(cls, "getStacks", obj0);

            Method reqMethod = findAccessibleMethodByName(cls, "request", 3);
            if (reqMethod == null) {
                reqMethod = findAccessibleMethodByName(cls, "request", -1);
            }
            MethodHandle mhSsnRequest = reqMethod != null ? unreflectRaw(reqMethod) : null;
            Class<?>[] ssnReqParams = reqMethod != null ? reqMethod.getParameterTypes() : null;

            MethodHandle mhSsnInsert2 = resolveExactHandle(
                    cls, "insertStack",
                    MethodType.methodType(Object.class, Object.class, ItemStack.class, boolean.class),
                    ItemStack.class, boolean.class);
            MethodHandle mhSsnInsert1 = mhSsnInsert2 == null
                    ? resolveExactHandle(
                            cls, "insertStack",
                            MethodType.methodType(Object.class, Object.class, ItemStack.class),
                            ItemStack.class)
                    : null;

            MethodHandle mhGetStorageWrapper0 = resolveExactHandle(cls, "getStorageWrapper", obj0);
            MethodHandle mhGetInventoryHandler0 = resolveExactHandle(cls, "getInventoryHandler", obj0);
            MethodHandle mhGetSlots0 = resolveNumericIntHandle(cls, "getSlots", int0);
            MethodHandle mhGetStackInSlot1 = resolveExactHandle(cls, "getStackInSlot", stackInt1, int.class);
            MethodHandle mhExtractItem3 = resolveExactHandle(cls, "extractItem", extract3, int.class, int.class, boolean.class);
            MethodHandle mhInsertItem3 = resolveExactHandle(cls, "insertItem", insert3, int.class, ItemStack.class, boolean.class);
            MethodHandle mhGetSlotLimit1 = resolveNumericIntHandle(cls, "getSlotLimit", intInt1, int.class);

            MethodHandle mhGetGroup0 = resolveExactHandle(cls, "getGroup", obj0);
            MethodHandle mhGetDrawerCount0 = resolveNumericIntHandle(cls, "getDrawerCount", int0);
            MethodHandle mhGetDrawer1 = resolveExactHandle(cls, "getDrawer", objInt1, int.class);
            MethodHandle mhGetStoredItemPrototype0 = resolveExactHandle(cls, "getStoredItemPrototype", obj0);
            MethodHandle mhGetStoredItemCount0 = resolveNumericIntHandle(cls, "getStoredItemCount", int0);
            MethodHandle mhGetMaxCapacity0 = resolveNumericIntHandle(cls, "getMaxCapacity", int0);
            MethodHandle mhSetStoredItemCount1 = resolveExactHandle(cls, "setStoredItemCount", voidInt1, int.class);

            return new ReflectClassMeta(
                    mhGetGridNode0, mhGetMainNode0, mhGetGrid0, mhGetKey0, mhGetLongValue0,
                    mhSimulation0, mhSuccessful0, mhErrorCode0, isAe2CraftingTerm,
                    mhGetNetworkForItem0, mhGetContainerProvider0, mhGetNode0, mhGetNetwork0,
                    mhResource0, mhAmount0, mhGetOutputs0, mhStartTask, startTaskParams,
                    mhGetMain0, mhGetBlockPos0, mhGetStacks0, mhSsnRequest, ssnReqParams,
                    mhSsnInsert2, mhSsnInsert1,
                    isSoph, mhGetStorageWrapper0, mhGetInventoryHandler0, mhGetSlots0,
                    mhGetStackInSlot1, mhExtractItem3, mhInsertItem3, mhGetSlotLimit1,
                    mhGetGroup0, mhGetDrawerCount0, mhGetDrawer1, mhGetStoredItemPrototype0,
                    mhGetStoredItemCount0, mhGetMaxCapacity0, mhSetStoredItemCount1
            );
        }
    }

    static ReflectClassMeta reflectMetaFor(Class<?> cls) {
        return REFLECT_META.get(cls);
    }

    private static MethodHandle resolveExactHandle(
            Class<?> cls, String name, MethodType adaptedType, Class<?>... paramTypes
    ) {
        Method m = findPublicAccessibleMethod(cls, name, paramTypes);
        if (m == null) {
            return null;
        }
        return unreflectAdapted(m, adaptedType);
    }

    private static MethodHandle resolveNumericLongHandle(Class<?> cls, String name, MethodType adaptedType) {
        Method m = findPublicAccessibleMethod(cls, name);
        if (m == null) {
            return null;
        }
        Class<?> rt = m.getReturnType();
        if (rt == long.class || rt == int.class || rt == short.class || rt == byte.class) {
            return unreflectAdapted(m, adaptedType);
        }
        if (Number.class.isAssignableFrom(rt)) {
            MethodHandle raw = unreflectAdapted(m, MethodType.methodType(Object.class, Object.class));
            if (raw != null) {
                try {
                    MethodHandle conv = MethodHandles.lookup().findStatic(
                            CompanionStorageNetworkBridge.class, "toLong",
                            MethodType.methodType(long.class, Object.class));
                    return MethodHandles.filterReturnValue(raw, conv);
                } catch (Throwable ignored) {
                }
            }
        }
        return null;
    }

    private static MethodHandle resolveNumericIntHandle(
            Class<?> cls, String name, MethodType adaptedType, Class<?>... paramTypes
    ) {
        Method m = findPublicAccessibleMethod(cls, name, paramTypes);
        if (m == null) {
            return null;
        }
        Class<?> rt = m.getReturnType();
        if (rt == int.class || rt == short.class || rt == byte.class) {
            return unreflectAdapted(m, adaptedType);
        }
        if (rt == long.class) {
            try {
                MethodHandle raw = unreflectRaw(m);
                if (raw != null) {
                    MethodHandle narrowed = MethodHandles.explicitCastArguments(raw, adaptedType);
                    return narrowed;
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }

    private static MethodHandle resolveBooleanHandle(Class<?> cls, String name, MethodType adaptedType) {
        Method m = findPublicAccessibleMethod(cls, name);
        if (m == null) {
            return null;
        }
        Class<?> rt = m.getReturnType();
        if (rt == boolean.class || rt == Boolean.class) {
            return unreflectAdapted(m, adaptedType);
        }
        return null;
    }

    /**
     * Resolves a public method preferring a public declaring class or public interface so
     * {@link MethodHandles#publicLookup()} succeeds on package-private/private implementation
     * classes (e.g. FastUtil {@code Object2LongOpenHashMap$MapEntry}, AE2/RS2 internal parts).
     */
    private static Method findPublicAccessibleMethod(Class<?> cls, String name, Class<?>... paramTypes) {
        if (cls == null || name == null) {
            return null;
        }
        if (Modifier.isPublic(cls.getModifiers())) {
            try {
                Method m = cls.getMethod(name, paramTypes);
                if (Modifier.isPublic(m.getDeclaringClass().getModifiers())) {
                    return m;
                }
            } catch (Throwable ignored) {
            }
        }
        // Walk implemented interfaces and superclasses for a public declaring type
        Method ifaceMethod = findMethodInPublicHierarchy(cls, name, paramTypes);
        if (ifaceMethod != null) {
            return ifaceMethod;
        }
        // Last resort: direct lookup on cls (works for same-package / test classes)
        try {
            return cls.getMethod(name, paramTypes);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Method findMethodInPublicHierarchy(Class<?> cls, String name, Class<?>... paramTypes) {
        for (Class<?> cur = cls; cur != null && cur != Object.class; cur = cur.getSuperclass()) {
            if (Modifier.isPublic(cur.getModifiers())) {
                try {
                    Method m = cur.getDeclaredMethod(name, paramTypes);
                    if (Modifier.isPublic(m.getModifiers())) {
                        return m;
                    }
                } catch (Throwable ignored) {
                }
            }
            for (Class<?> iface : cur.getInterfaces()) {
                Method m = findMethodInPublicInterfaceTree(iface, name, paramTypes);
                if (m != null) {
                    return m;
                }
            }
        }
        return null;
    }

    private static Method findMethodInPublicInterfaceTree(Class<?> iface, String name, Class<?>... paramTypes) {
        if (Modifier.isPublic(iface.getModifiers())) {
            try {
                return iface.getMethod(name, paramTypes);
            } catch (Throwable ignored) {
            }
        }
        for (Class<?> parent : iface.getInterfaces()) {
            Method m = findMethodInPublicInterfaceTree(parent, name, paramTypes);
            if (m != null) {
                return m;
            }
        }
        return null;
    }

    private static Method findAccessibleMethodByName(Class<?> cls, String name, int paramCount) {
        if (cls == null || name == null) {
            return null;
        }
        try {
            Method fallback = null;
            for (Method m : cls.getMethods()) {
                if (m.getName().equals(name) && (paramCount < 0 || m.getParameterCount() == paramCount)) {
                    if (Modifier.isPublic(m.getDeclaringClass().getModifiers())) {
                        return m;
                    }
                    Method viaPublic = findMethodInPublicHierarchy(cls, name, m.getParameterTypes());
                    if (viaPublic != null) {
                        return viaPublic;
                    }
                    if (fallback == null) {
                        fallback = m;
                    }
                }
            }
            return fallback;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static MethodHandle unreflectRaw(Method m) {
        if (m == null) {
            return null;
        }
        try {
            return PUBLIC_LOOKUP.unreflect(m);
        } catch (Throwable ignored) {
        }
        try {
            m.setAccessible(true);
            return MethodHandles.lookup().unreflect(m);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static MethodHandle unreflectAdapted(Method m, MethodType adaptedType) {
        MethodHandle raw = unreflectRaw(m);
        if (raw == null) {
            return null;
        }
        try {
            return raw.asType(adaptedType);
        } catch (Throwable ignored) {
            return null;
        }
    }

    // =========================================================================
    // Internal ItemStack, Inventory, and Reflection Utilities
    // =========================================================================

    private static boolean matchesStackQuery(ItemStack stack, String query) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (query == null || query.isEmpty()) {
            return true;
        }
        int qStart = trimStart(query);
        int qEnd = trimEnd(query, qStart);
        if (qStart >= qEnd || (query.charAt(qStart) >= 0x80 && query.isBlank())) {
            return true;
        }
        if (isWildcardSpan(query, qStart, qEnd, qEnd - qStart)) {
            return true;
        }
        String id = itemIdOf(stack);
        if (query.charAt(qStart) == '#') {
            // Avoid getHoverName() and HashSet allocation on #tag queries: check stack tags directly
            if (matchesItemStackTagDirectly(stack, query, qStart + 1, qEnd)) {
                return true;
            }
            int colon = id.indexOf(':');
            int pStart = colon >= 0 ? colon + 1 : 0;
            int tStart = qStart + 1;
            while (tStart < qEnd && query.charAt(tStart) <= ' ') {
                tStart++;
            }
            if (tStart < qEnd && query.charAt(tStart) == '#') {
                tStart++;
            }
            int heuristic = classifyHeuristicTag(query, tStart, qEnd);
            return heuristic != HEURISTIC_NONE && matchesHeuristicTag(id, pStart, id.length(), heuristic);
        }
        // Fast path: check itemId first before allocating Component/String via stack.getHoverName()
        if (matchesStorageQuery(id, null, null, query)) {
            return true;
        }
        String name = stack.getHoverName().getString();
        return matchesStorageQuery(id, name, null, query);
    }

    private static boolean matchesItemStackTagDirectly(ItemStack stack, String rawTag, int rawStart, int rawEnd) {
        int tStart = rawStart;
        while (tStart < rawEnd && rawTag.charAt(tStart) <= ' ') {
            tStart++;
        }
        int tEnd = rawEnd;
        while (tEnd > tStart && rawTag.charAt(tEnd - 1) <= ' ') {
            tEnd--;
        }
        if (tStart >= tEnd) {
            return false;
        }
        if (rawTag.charAt(tStart) == '#') {
            tStart++;
        }
        final int tagStart = tStart;
        final int tagEnd = tEnd;
        final int tagLen = tagEnd - tagStart;
        boolean hasColon = false;
        for (int i = tagStart; i < tagEnd; i++) {
            if (rawTag.charAt(i) == ':') {
                hasColon = true;
                break;
            }
        }
        final boolean tagHasColon = hasColon;
        try {
            return stack.tags().anyMatch(tagKey -> {
                Identifier loc = tagKey.location();
                if (loc == null) {
                    return false;
                }
                String path = loc.getPath();
                if (!tagHasColon) {
                    return path.length() == tagLen
                            && equalsIgnoreCaseSpan(path, 0, path.length(), rawTag, tagStart, tagEnd);
                }
                String ns = loc.getNamespace();
                if (ns.length() + 1 + path.length() != tagLen) {
                    return false;
                }
                return rawTag.charAt(tagStart + ns.length()) == ':'
                        && equalsIgnoreCaseSpan(ns, 0, ns.length(), rawTag, tagStart, tagStart + ns.length())
                        && equalsIgnoreCaseSpan(path, 0, path.length(), rawTag, tagStart + ns.length() + 1, tagEnd);
            });
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean matchesAnyStackQuery(ItemStack stack, List<String> queries) {
        for (int i = 0, n = queries.size(); i < n; i++) {
            if (matchesStackQuery(stack, queries.get(i))) {
                return true;
            }
        }
        return false;
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Item item = stack.getItem();
        String cached = ITEM_ID_CACHE.get(item);
        if (cached != null) {
            return cached;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        if (key == null) {
            return "";
        }
        String id = key.toString().toLowerCase(Locale.ROOT);
        if (ITEM_ID_CACHE.size() < ITEM_ID_CACHE_CAP) {
            ITEM_ID_CACHE.putIfAbsent(item, id);
        }
        return id;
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
        if (offhand == null || offhand.isEmpty() || filter == null || filter.isEmpty()) {
            return false;
        }
        int qStart = trimStart(filter);
        int qEnd = trimEnd(filter, qStart);
        if (qStart >= qEnd || (filter.charAt(qStart) >= 0x80 && filter.isBlank())) {
            return false;
        }
        if (isWildcardSpan(filter, qStart, qEnd, qEnd - qStart)) {
            return false;
        }
        return matchesStackQuery(offhand, filter);
    }

    private static boolean shouldDepositOffhandAny(List<String> filters, ItemStack offhand) {
        if (offhand == null || offhand.isEmpty()) {
            return false;
        }
        for (int i = 0, n = filters.size(); i < n; i++) {
            if (shouldDepositOffhandStack(filters.get(i), offhand)) {
                return true;
            }
        }
        return false;
    }

    private static int depositMatchingSlots(
            CompanionInventory inv,
            String filter,
            Map<String, Integer> movedByItem,
            ToIntFunction<ItemStack> inserter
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

    private static int depositMatchingBatchSlots(
            CompanionInventory inv,
            List<String> filters,
            Map<String, Integer> movedByItem,
            ToIntFunction<ItemStack> inserter
    ) {
        int moved = 0;
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack stack = inv.getItem(i);
            if (stack.isEmpty() || !matchesAnyStackQuery(stack, filters)) {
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
        if (shouldDepositOffhandAny(filters, offhand)) {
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

    private static boolean hasAnyMatchingAnyInInventory(CompanionInventory inv, List<String> filters) {
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && matchesAnyStackQuery(st, filters)) {
                return true;
            }
        }
        return shouldDepositOffhandAny(filters, inv.getOffHand());
    }

    static ItemStack insertIntoVanillaContainer(Container container, ItemStack stack) {
        ItemStack remaining = stack.copy();
        int size = container.getContainerSize();
        for (int i = 0; i < size && !remaining.isEmpty(); i++) {
            ItemStack cur = container.getItem(i);
            if (!cur.isEmpty() && canSafelyInsertSlot(container, i, remaining)
                    && ItemStack.isSameItemSameComponents(cur, remaining)) {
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
            if (container.getItem(i).isEmpty() && canSafelyInsertSlot(container, i, remaining)) {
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
