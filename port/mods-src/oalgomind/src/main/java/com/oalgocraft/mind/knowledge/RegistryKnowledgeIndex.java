package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EntityDimensions;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Tool;
import net.minecraft.world.item.component.Weapon;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.material.Fluid;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.capabilities.BlockCapability;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.EntityCapability;
import net.neoforged.neoforge.capabilities.ItemCapability;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.access.ItemAccess;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;
import net.neoforged.neoforgespi.language.IModInfo;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Live runtime registry knowledge indexer for OalgoCraft (MC 26.4 / NeoForge 26.4.0.32-beta).
 *
 * <p>Lazily builds an immutable, thread-safe snapshot across all loaded mods, blocks, items,
 * fluids, entity types, menu types, creative tabs, and registry tags using
 * {@link net.minecraft.resources.Identifier}. Reindexing swaps the snapshot atomically via
 * {@link AtomicReference} so concurrent RPC readers never block on background rebuilds.
 */
public final class RegistryKnowledgeIndex {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.knowledge.registry");

    public static final int DEFAULT_SEARCH_LIMIT = 25;
    public static final int MAX_SEARCH_LIMIT = 200;
    public static final int DEFAULT_MODS_LIMIT = 100;
    public static final int MAX_MODS_LIMIT = 500;
    public static final int DEFAULT_TAGS_LIMIT = 50;
    public static final int MAX_TAGS_LIMIT = 200;
    public static final int DEFAULT_MEMBER_LIMIT = 50;
    public static final int MAX_MEMBER_LIMIT = 500;
    private static final int TAG_SAMPLE_LIMIT = 16;

    private static final Field BLOCK_CAP_PROVIDERS_FIELD = resolveProvidersField(BlockCapability.class);
    private static final Field ITEM_CAP_PROVIDERS_FIELD = resolveProvidersField(ItemCapability.class);
    private static final Field ENTITY_CAP_PROVIDERS_FIELD = resolveProvidersField(EntityCapability.class);

    private final AtomicReference<Snapshot> snapshotRef = new AtomicReference<>();
    private final AtomicBoolean rebuilding = new AtomicBoolean(false);
    private final Object buildLock = new Object();
    private volatile boolean shutdownRequested;
    private volatile Thread activeWorker;
    private volatile String lastBuildError;

    public RegistryKnowledgeIndex() {
    }

    public void register() {
        register(MindContext.get());
    }

    public void register(MindContext ctx) {
        ctx.registerService(RegistryKnowledgeIndex.class, this);
        ctx.registerRpc("knowledge.mods", this::rpcMods);
        ctx.registerRpc("knowledge.search", this::rpcSearch);
        ctx.registerRpc("knowledge.describe", this::rpcDescribe);
        ctx.registerRpc("knowledge.tags", this::rpcTags);
        ctx.registerRpc("knowledge.stats", this::rpcStats);
        ctx.registerRpc("knowledge.reindex", this::rpcReindex);
        LOG.info("[oalgomind] RegistryKnowledgeIndex RPCs registered (lazy build enabled)");
    }

    public boolean isIndexed() {
        return snapshotRef.get() != null;
    }

    public boolean isRebuilding() {
        return rebuilding.get();
    }

    public Snapshot ensureSnapshot() {
        Snapshot current = snapshotRef.get();
        if (current != null) {
            return current;
        }
        synchronized (buildLock) {
            current = snapshotRef.get();
            if (current != null) {
                return current;
            }
            return rebuildLocked();
        }
    }

    public Snapshot reindex() {
        synchronized (buildLock) {
            return rebuildLocked();
        }
    }

    /**
     * Triggers a non-blocking snapshot rebuild on a daemon thread.
     *
     * @return {@code true} if a new rebuild was launched, {@code false} if one is already active.
     */
    public boolean reindexAsync() {
        if (!rebuilding.compareAndSet(false, true)) {
            return false;
        }
        shutdownRequested = false;
        Thread worker = new Thread(() -> {
            try {
                if (shutdownRequested || Thread.currentThread().isInterrupted()) {
                    return;
                }
                synchronized (buildLock) {
                    if (shutdownRequested || Thread.currentThread().isInterrupted()) {
                        return;
                    }
                    rebuildInternal();
                }
            } catch (Throwable t) {
                if (!shutdownRequested) {
                    lastBuildError = t.getClass().getSimpleName() + ": " + t.getMessage();
                    LOG.warn("[oalgomind] Async registry reindex failed", t);
                }
            } finally {
                activeWorker = null;
                rebuilding.set(false);
            }
        }, "oalgomind-registry-indexer");
        worker.setDaemon(true);
        activeWorker = worker;
        worker.start();
        return true;
    }

    /** Stops any active async registry rebuild and releases cached snapshot memory. */
    public void shutdown() {
        shutdownRequested = true;
        Thread worker = activeWorker;
        activeWorker = null;
        if (worker != null && worker != Thread.currentThread()) {
            worker.interrupt();
            try {
                worker.join(1000L);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
        snapshotRef.set(null);
    }

    public void installSnapshotForTests(Snapshot snapshot) {
        snapshotRef.set(snapshot);
    }

    private Snapshot rebuildLocked() {
        rebuilding.set(true);
        try {
            return rebuildInternal();
        } catch (Throwable t) {
            lastBuildError = t.getClass().getSimpleName() + ": " + t.getMessage();
            throw t;
        } finally {
            rebuilding.set(false);
        }
    }

    private Snapshot rebuildInternal() {
        long startNanos = System.nanoTime();
        Snapshot snap = buildLiveSnapshot(startNanos);
        snapshotRef.set(snap);
        lastBuildError = null;
        LOG.info(
                "[oalgomind] Indexed registries in {} ms: mods={} blocks={} items={} fluids={} entities={} menus={} tags={}",
                snap.buildDurationMs(),
                snap.mods().size(),
                snap.blocks().size(),
                snap.items().size(),
                snap.fluids().size(),
                snap.entities().size(),
                snap.menus().size(),
                snap.allTags().size()
        );
        return snap;
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcMods(JsonObject params) {
        Snapshot snap = ensureSnapshot();
        String query = normalizeQuery(JsonUtil.getString(params, "query", JsonUtil.getString(params, "q", "")));
        int offset = Math.max(0, JsonUtil.getInt(params, "offset", 0));
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_MODS_LIMIT), 1, MAX_MODS_LIMIT);

        List<ModEntry> matched = new ArrayList<>();
        if (query.isEmpty()) {
            matched.addAll(snap.mods());
        } else {
            List<String> tokens = tokenizeQuery(query);
            List<ScoredMod> scored = new ArrayList<>();
            for (ModEntry mod : snap.mods()) {
                int score = scoreMod(mod, query, tokens);
                if (score > 0) {
                    scored.add(new ScoredMod(mod, score));
                }
            }
            scored.sort(Comparator.comparingInt(ScoredMod::score).reversed()
                    .thenComparing(s -> s.mod().modId()));
            for (ScoredMod s : scored) {
                matched.add(s.mod());
            }
        }

        int total = matched.size();
        int from = Math.min(offset, total);
        int to = Math.min(from + limit, total);

        JsonArray modsArr = new JsonArray();
        for (int i = from; i < to; i++) {
            modsArr.add(modToJson(matched.get(i), snap, false));
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("total", total);
        out.addProperty("offset", from);
        out.addProperty("limit", limit);
        out.addProperty("returned", modsArr.size());
        out.add("mods", modsArr);
        return out;
    }

    private JsonObject rpcSearch(JsonObject params) {
        long startNanos = System.nanoTime();
        Snapshot snap = ensureSnapshot();
        String query = JsonUtil.getString(params, "query", JsonUtil.getString(params, "q", ""));
        String type = JsonUtil.getString(params, "type", "all");
        String modId = JsonUtil.getString(params, "modId", JsonUtil.getString(params, "mod", ""));
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_SEARCH_LIMIT), 1, MAX_SEARCH_LIMIT);
        boolean includeTags = JsonUtil.getBool(params, "includeTags", false);

        SearchResult result = searchSnapshot(snap, query, type, modId, limit);

        JsonArray resultsArr = new JsonArray();
        for (SearchHit hit : result.hits()) {
            resultsArr.add(hitToJson(hit, includeTags));
        }

        double durationMs = (System.nanoTime() - startNanos) / 1_000_000.0;
        JsonObject out = JsonUtil.ok();
        out.addProperty("query", query != null ? query : "");
        out.addProperty("type", normalizeType(type));
        out.addProperty("modId", result.effectiveModId());
        out.addProperty("totalMatches", result.totalMatches());
        out.addProperty("returned", resultsArr.size());
        out.addProperty("durationMs", round2(durationMs));
        out.add("results", resultsArr);
        return out;
    }

    private JsonObject rpcDescribe(JsonObject params) {
        String rawId = JsonUtil.getString(params, "id", "").trim();
        if (rawId.isEmpty()) {
            return JsonUtil.err("BAD_PARAM", "Parameter 'id' is required");
        }
        String kind = normalizeType(JsonUtil.getString(params, "kind", "auto"));
        boolean probeCaps = JsonUtil.getBool(params, "probeCapabilities", true);

        Snapshot snap = ensureSnapshot();

        if ("mod".equals(kind)) {
            ModEntry mod = snap.modsById().get(rawId.toLowerCase(Locale.ROOT));
            if (mod == null) {
                return notFound(rawId, kind);
            }
            return describeMod(mod, snap);
        }

        if ("tag".equals(kind) || ("auto".equals(kind) && rawId.startsWith("#"))) {
            String tagStr = stripLeadingHash(rawId).toLowerCase(Locale.ROOT);
            Identifier parsedTag = Identifier.tryParse(tagStr);
            if (parsedTag == null) {
                return JsonUtil.err("INVALID_ID", "Invalid Identifier for tag: " + rawId);
            }
            String normTag = parsedTag.toString();
            List<TagEntry> entries = snap.tagsById().get(normTag);
            if (entries == null || entries.isEmpty()) {
                return notFound(normTag, "tag");
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("id", normTag);
            out.addProperty("kind", "tag");
            out.addProperty("found", true);
            JsonArray detailsArr = new JsonArray();
            for (TagEntry t : entries) {
                detailsArr.add(tagToJson(t, snap, MAX_MEMBER_LIMIT, true));
            }
            out.add("details", detailsArr);
            return out;
        }

        if ("auto".equals(kind) && !rawId.contains(":")) {
            ModEntry maybeMod = snap.modsById().get(rawId.toLowerCase(Locale.ROOT));
            Identifier defaultNs = Identifier.tryParse(rawId.toLowerCase(Locale.ROOT));
            boolean existsInDefaultNs = defaultNs != null && (
                    snap.blocksById().containsKey(defaultNs.toString())
                            || snap.itemsById().containsKey(defaultNs.toString())
                            || snap.fluidsById().containsKey(defaultNs.toString())
                            || snap.entitiesById().containsKey(defaultNs.toString())
                            || snap.menusById().containsKey(defaultNs.toString())
            );
            if (maybeMod != null && !existsInDefaultNs) {
                return describeMod(maybeMod, snap);
            }
        }

        Identifier parsed = Identifier.tryParse(rawId.toLowerCase(Locale.ROOT));
        if (parsed == null) {
            return JsonUtil.err("INVALID_ID", "Invalid Identifier: " + rawId);
        }
        String normId = parsed.toString();

        List<String> availableKinds = new ArrayList<>(5);
        if (snap.blocksById().containsKey(normId)) availableKinds.add("block");
        if (snap.itemsById().containsKey(normId)) availableKinds.add("item");
        if (snap.fluidsById().containsKey(normId)) availableKinds.add("fluid");
        if (snap.entitiesById().containsKey(normId)) availableKinds.add("entity");
        if (snap.menusById().containsKey(normId)) availableKinds.add("menu");

        String resolvedKind = kind;
        if ("auto".equals(resolvedKind) || "all".equals(resolvedKind)) {
            if (availableKinds.contains("block")) {
                resolvedKind = "block";
            } else if (availableKinds.contains("item")) {
                resolvedKind = "item";
            } else if (availableKinds.contains("fluid")) {
                resolvedKind = "fluid";
            } else if (availableKinds.contains("entity")) {
                resolvedKind = "entity";
            } else if (availableKinds.contains("menu")) {
                resolvedKind = "menu";
            } else {
                return notFound(normId, "auto");
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("id", normId);
        out.addProperty("kind", resolvedKind);
        out.addProperty("found", true);

        JsonObject related = new JsonObject();
        JsonArray alsoExists = new JsonArray();
        for (String k : availableKinds) {
            if (!k.equals(resolvedKind)) {
                alsoExists.add(k);
            }
        }
        if (!alsoExists.isEmpty()) {
            out.add("alsoExistsAs", alsoExists);
        }

        switch (resolvedKind) {
            case "block" -> {
                BlockEntry entry = snap.blocksById().get(normId);
                if (entry == null) return notFound(normId, resolvedKind);
                out.add("details", blockToJson(entry, true));
                if (entry.itemId() != null) {
                    related.addProperty("itemId", entry.itemId());
                }
                if (probeCaps) {
                    out.add("capabilities", probeCapabilities(normId, "block"));
                }
            }
            case "item" -> {
                ItemEntry entry = snap.itemsById().get(normId);
                if (entry == null) return notFound(normId, resolvedKind);
                out.add("details", itemToJson(entry, true));
                if (entry.blockId() != null) {
                    related.addProperty("blockId", entry.blockId());
                }
                if (probeCaps) {
                    out.add("capabilities", probeCapabilities(normId, "item"));
                }
            }
            case "fluid" -> {
                FluidEntry entry = snap.fluidsById().get(normId);
                if (entry == null) return notFound(normId, resolvedKind);
                out.add("details", fluidToJson(entry, true));
                if (entry.bucketItemId() != null) {
                    related.addProperty("bucketItemId", entry.bucketItemId());
                }
            }
            case "entity" -> {
                EntityEntry entry = snap.entitiesById().get(normId);
                if (entry == null) return notFound(normId, resolvedKind);
                out.add("details", entityToJson(entry, true));
                if (probeCaps) {
                    out.add("capabilities", probeCapabilities(normId, "entity"));
                }
            }
            case "menu" -> {
                MenuEntry entry = snap.menusById().get(normId);
                if (entry == null) return notFound(normId, resolvedKind);
                out.add("details", menuToJson(entry));
            }
            default -> {
                return JsonUtil.err("BAD_PARAM", "Unsupported kind: " + kind);
            }
        }

        ModEntry owningMod = snap.modsById().get(parsed.getNamespace());
        if (owningMod != null) {
            JsonObject modRef = new JsonObject();
            modRef.addProperty("modId", owningMod.modId());
            modRef.addProperty("displayName", owningMod.displayName());
            modRef.addProperty("version", owningMod.version());
            related.add("mod", modRef);
        }
        if (related.size() > 0) {
            out.add("related", related);
        }
        return out;
    }

    private JsonObject rpcTags(JsonObject params) {
        Snapshot snap = ensureSnapshot();
        String kind = normalizeType(JsonUtil.getString(params, "kind", JsonUtil.getString(params, "type", "all")));
        String exactTag = stripLeadingHash(JsonUtil.getString(params, "tag", "").trim().toLowerCase(Locale.ROOT));
        String query = stripLeadingHash(normalizeQuery(JsonUtil.getString(params, "query", JsonUtil.getString(params, "q", ""))));
        String modId = JsonUtil.getString(params, "modId", JsonUtil.getString(params, "mod", "")).trim().toLowerCase(Locale.ROOT);
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_TAGS_LIMIT), 1, MAX_TAGS_LIMIT);
        int memberLimit = clamp(JsonUtil.getInt(params, "memberLimit", DEFAULT_MEMBER_LIMIT), 1, MAX_MEMBER_LIMIT);

        if (!exactTag.isEmpty()) {
            Identifier parsed = Identifier.tryParse(exactTag);
            String norm = parsed != null ? parsed.toString() : exactTag;
            List<TagEntry> found = snap.tagsById().getOrDefault(norm, List.of());
            JsonArray matches = new JsonArray();
            for (TagEntry t : found) {
                if ("all".equals(kind) || t.kind().equals(kind)) {
                    matches.add(tagToJson(t, snap, memberLimit, true));
                }
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("tag", norm);
            out.addProperty("kind", kind);
            out.addProperty("found", !matches.isEmpty());
            out.add("matches", matches);
            return out;
        }

        List<TagEntry> candidates = selectTags(snap, kind, modId);
        List<TagEntry> filtered;
        if (query.isEmpty()) {
            filtered = candidates;
        } else {
            List<String> tokens = tokenizeQuery(query);
            List<ScoredTag> scored = new ArrayList<>();
            for (TagEntry t : candidates) {
                int s = scoreTag(t, query, tokens);
                if (s > 0) {
                    scored.add(new ScoredTag(t, s));
                }
            }
            scored.sort((a, b) -> {
                int c = Integer.compare(b.score(), a.score());
                if (c != 0) return c;
                c = Integer.compare(b.tag().memberCount(), a.tag().memberCount());
                if (c != 0) return c;
                return a.tag().id().compareTo(b.tag().id());
            });
            filtered = new ArrayList<>(scored.size());
            for (ScoredTag st : scored) {
                filtered.add(st.tag());
            }
        }

        int total = filtered.size();
        int count = Math.min(limit, total);
        JsonArray tagsArr = new JsonArray();
        for (int i = 0; i < count; i++) {
            tagsArr.add(tagToJson(filtered.get(i), snap, memberLimit, false));
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("kind", kind);
        out.addProperty("query", query);
        out.addProperty("modId", modId);
        out.addProperty("total", total);
        out.addProperty("returned", tagsArr.size());
        out.add("tags", tagsArr);
        return out;
    }

    private JsonObject rpcStats(JsonObject params) {
        boolean ensureBuilt = JsonUtil.getBool(params, "ensureBuilt", true);
        Snapshot snap = ensureBuilt ? ensureSnapshot() : snapshotRef.get();

        JsonObject out = JsonUtil.ok();
        out.addProperty("indexed", snap != null);
        out.addProperty("rebuilding", rebuilding.get());
        if (lastBuildError != null) {
            out.addProperty("lastBuildError", lastBuildError);
        }
        if (snap == null) {
            return out;
        }

        out.addProperty("buildTimestampMs", snap.buildTimestampMs());
        out.addProperty("buildDurationMs", snap.buildDurationMs());
        out.add("counts", countsToJson(snap));

        List<ModEntry> topMods = new ArrayList<>(snap.mods());
        topMods.sort((a, b) -> {
            int cb = snap.totalEntriesForMod(b.modId());
            int ca = snap.totalEntriesForMod(a.modId());
            int cmp = Integer.compare(cb, ca);
            return cmp != 0 ? cmp : a.modId().compareTo(b.modId());
        });
        JsonArray topArr = new JsonArray();
        int topN = Math.min(20, topMods.size());
        for (int i = 0; i < topN; i++) {
            ModEntry m = topMods.get(i);
            JsonObject mo = new JsonObject();
            mo.addProperty("modId", m.modId());
            mo.addProperty("displayName", m.displayName());
            mo.addProperty("blocks", snap.blocksByMod().getOrDefault(m.modId(), List.of()).size());
            mo.addProperty("items", snap.itemsByMod().getOrDefault(m.modId(), List.of()).size());
            mo.addProperty("fluids", snap.fluidsByMod().getOrDefault(m.modId(), List.of()).size());
            mo.addProperty("entities", snap.entitiesByMod().getOrDefault(m.modId(), List.of()).size());
            mo.addProperty("menus", snap.menusByMod().getOrDefault(m.modId(), List.of()).size());
            topArr.add(mo);
        }
        out.add("topMods", topArr);
        return out;
    }

    private JsonObject rpcReindex(JsonObject params) {
        boolean async = JsonUtil.getBool(params, "async", false);
        if (async) {
            boolean started = reindexAsync();
            JsonObject out = JsonUtil.ok();
            out.addProperty("status", started ? "started" : "already_running");
            out.addProperty("indexed", isIndexed());
            out.addProperty("rebuilding", rebuilding.get());
            return out;
        }
        Snapshot snap = reindex();
        JsonObject out = JsonUtil.ok();
        out.addProperty("status", "reindexed");
        out.addProperty("buildTimestampMs", snap.buildTimestampMs());
        out.addProperty("buildDurationMs", snap.buildDurationMs());
        out.add("counts", countsToJson(snap));
        return out;
    }

    // -------------------------------------------------------------------------
    // Capability Probe Helper (Reusable by other subsystems)
    // -------------------------------------------------------------------------

    /**
     * Probes NeoForge 26.4 registered capabilities (and safe default-stack live handlers for items)
     * for a queried block, item, or entity {@link Identifier} string.
     */
    public JsonObject probeCapabilities(String idStr, String kindHint) {
        JsonObject out = new JsonObject();
        if (idStr == null || idStr.isBlank()) {
            out.addProperty("found", false);
            out.addProperty("error", "empty id");
            return out;
        }
        Identifier id = Identifier.tryParse(idStr.trim().toLowerCase(Locale.ROOT));
        if (id == null) {
            out.addProperty("found", false);
            out.addProperty("error", "invalid Identifier: " + idStr);
            return out;
        }
        out.addProperty("id", id.toString());
        String kind = normalizeType(kindHint == null ? "auto" : kindHint);

        if ("block".equals(kind) || ("auto".equals(kind) && BuiltInRegistries.BLOCK.containsKey(id))) {
            Optional<Block> blockOpt = BuiltInRegistries.BLOCK.getOptional(id);
            if (blockOpt.isPresent()) {
                return probeBlockCapabilities(id, blockOpt.get());
            }
        }
        if ("item".equals(kind) || ("auto".equals(kind) && BuiltInRegistries.ITEM.containsKey(id))) {
            Optional<Item> itemOpt = BuiltInRegistries.ITEM.getOptional(id);
            if (itemOpt.isPresent()) {
                return probeItemCapabilities(id, itemOpt.get());
            }
        }
        if ("entity".equals(kind) || ("auto".equals(kind) && BuiltInRegistries.ENTITY_TYPE.containsKey(id))) {
            Optional<EntityType<?>> entityOpt = BuiltInRegistries.ENTITY_TYPE.getOptional(id);
            if (entityOpt.isPresent()) {
                return probeEntityCapabilities(id, entityOpt.get());
            }
        }
        out.addProperty("found", false);
        out.addProperty("kind", kind);
        return out;
    }

    public static JsonObject probeBlockCapabilities(Identifier id, Block block) {
        JsonObject out = new JsonObject();
        out.addProperty("found", true);
        out.addProperty("kind", "block");
        out.addProperty("id", id.toString());

        BlockState state = null;
        boolean hasBlockEntity = block instanceof EntityBlock;
        try {
            state = block.defaultBlockState();
            hasBlockEntity = hasBlockEntity || state.hasBlockEntity();
        } catch (Throwable ignored) {
        }
        out.addProperty("hasBlockEntity", hasBlockEntity);

        JsonArray beTypes = new JsonArray();
        try {
            for (Identifier beId : BuiltInRegistries.BLOCK_ENTITY_TYPE.keySet()) {
                BlockEntityType<?> beType = BuiltInRegistries.BLOCK_ENTITY_TYPE.getValue(beId);
                if (beType != null && beType.getValidBlocks().contains(block)) {
                    beTypes.add(beId.toString());
                }
            }
        } catch (Throwable ignored) {
        }
        if (!beTypes.isEmpty()) {
            out.add("blockEntityTypes", beTypes);
        }

        List<String> registered = new ArrayList<>();
        boolean hasItemCap = false;
        boolean hasFluidCap = false;
        boolean hasEnergyCap = false;
        boolean fieldAccessible = BLOCK_CAP_PROVIDERS_FIELD != null;

        if (fieldAccessible) {
            try {
                for (BlockCapability<?, ?> cap : BlockCapability.getAll()) {
                    if (hasProviderFor(BLOCK_CAP_PROVIDERS_FIELD, cap, block)) {
                        String capName = cap.name().toString();
                        registered.add(capName);
                        if (cap == Capabilities.Item.BLOCK) hasItemCap = true;
                        else if (cap == Capabilities.Fluid.BLOCK) hasFluidCap = true;
                        else if (cap == Capabilities.Energy.BLOCK) hasEnergyCap = true;
                    }
                }
            } catch (Throwable t) {
                fieldAccessible = false;
                out.addProperty("registryProbeError", t.getClass().getSimpleName() + ": " + t.getMessage());
            }
        }

        Collections.sort(registered);
        out.addProperty("probeMethod", fieldAccessible ? "neoforge_capability_registry" : "unavailable");
        out.addProperty("hasItemHandler", hasItemCap);
        out.addProperty("hasFluidHandler", hasFluidCap);
        out.addProperty("hasEnergyHandler", hasEnergyCap);
        JsonArray regArr = new JsonArray();
        for (String s : registered) regArr.add(s);
        out.add("registeredCapabilities", regArr);

        try {
            Item asItem = block.asItem();
            if (asItem != null && asItem != Items.AIR) {
                Identifier itemId = BuiltInRegistries.ITEM.getKey(asItem);
                if (itemId != null) {
                    out.add("itemCapabilities", probeItemCapabilities(itemId, asItem));
                }
            }
        } catch (Throwable ignored) {
        }
        return out;
    }

    public static JsonObject probeItemCapabilities(Identifier id, Item item) {
        JsonObject out = new JsonObject();
        out.addProperty("found", true);
        out.addProperty("kind", "item");
        out.addProperty("id", id.toString());

        List<String> registered = new ArrayList<>();
        boolean hasItemCap = false;
        boolean hasFluidCap = false;
        boolean hasEnergyCap = false;
        boolean fieldAccessible = ITEM_CAP_PROVIDERS_FIELD != null;

        if (fieldAccessible) {
            try {
                for (ItemCapability<?, ?> cap : ItemCapability.getAll()) {
                    if (hasProviderFor(ITEM_CAP_PROVIDERS_FIELD, cap, item)) {
                        registered.add(cap.name().toString());
                        if (cap == Capabilities.Item.ITEM) hasItemCap = true;
                        else if (cap == Capabilities.Fluid.ITEM) hasFluidCap = true;
                        else if (cap == Capabilities.Energy.ITEM) hasEnergyCap = true;
                    }
                }
            } catch (Throwable t) {
                fieldAccessible = false;
                out.addProperty("registryProbeError", t.getClass().getSimpleName() + ": " + t.getMessage());
            }
        }

        JsonArray notes = new JsonArray();
        try {
            ItemStack stack = item.getDefaultInstance();
            if (stack != null && !stack.isEmpty()) {
                ItemAccess access = ItemAccess.forStack(stack);
                try {
                    ResourceHandler<ItemResource> itemHandler = Capabilities.Item.ITEM.getCapability(stack, access);
                    if (itemHandler != null) {
                        hasItemCap = true;
                        out.addProperty("itemSlots", itemHandler.size());
                    }
                } catch (Throwable t) {
                    notes.add("item: " + t.getClass().getSimpleName());
                }
                try {
                    ResourceHandler<FluidResource> fluidHandler = Capabilities.Fluid.ITEM.getCapability(stack, access);
                    if (fluidHandler != null) {
                        hasFluidCap = true;
                        int slots = fluidHandler.size();
                        long capacity = 0L;
                        long stored = 0L;
                        for (int i = 0; i < slots; i++) {
                            FluidResource res = fluidHandler.getResource(i);
                            stored += fluidHandler.getAmountAsLong(i);
                            capacity += fluidHandler.getCapacityAsLong(i, res);
                        }
                        out.addProperty("fluidSlots", slots);
                        out.addProperty("fluidStoredMb", stored);
                        out.addProperty("fluidCapacityMb", capacity);
                    }
                } catch (Throwable t) {
                    notes.add("fluid: " + t.getClass().getSimpleName());
                }
                try {
                    EnergyHandler energyHandler = Capabilities.Energy.ITEM.getCapability(stack, access);
                    if (energyHandler != null) {
                        hasEnergyCap = true;
                        out.addProperty("energyStored", energyHandler.getAmountAsLong());
                        out.addProperty("energyCapacity", energyHandler.getCapacityAsLong());
                    }
                } catch (Throwable t) {
                    notes.add("energy: " + t.getClass().getSimpleName());
                }
            }
        } catch (Throwable t) {
            notes.add("defaultInstance: " + t.getClass().getSimpleName());
        }

        Collections.sort(registered);
        out.addProperty("probeMethod", fieldAccessible ? "registry_and_default_stack" : "default_stack_only");
        out.addProperty("hasItemHandler", hasItemCap);
        out.addProperty("hasFluidHandler", hasFluidCap);
        out.addProperty("hasEnergyHandler", hasEnergyCap);
        JsonArray regArr = new JsonArray();
        for (String s : registered) regArr.add(s);
        out.add("registeredCapabilities", regArr);
        if (!notes.isEmpty()) {
            out.add("probeNotes", notes);
        }
        return out;
    }

    public static JsonObject probeEntityCapabilities(Identifier id, EntityType<?> entityType) {
        JsonObject out = new JsonObject();
        out.addProperty("found", true);
        out.addProperty("kind", "entity");
        out.addProperty("id", id.toString());

        List<String> registered = new ArrayList<>();
        boolean hasItemCap = false;
        boolean hasFluidCap = false;
        boolean hasEnergyCap = false;
        boolean fieldAccessible = ENTITY_CAP_PROVIDERS_FIELD != null;

        if (fieldAccessible) {
            try {
                for (EntityCapability<?, ?> cap : EntityCapability.getAll()) {
                    if (hasProviderFor(ENTITY_CAP_PROVIDERS_FIELD, cap, entityType)) {
                        registered.add(cap.name().toString());
                        if (cap == Capabilities.Item.ENTITY || cap == Capabilities.Item.ENTITY_AUTOMATION) {
                            hasItemCap = true;
                        } else if (cap == Capabilities.Fluid.ENTITY) {
                            hasFluidCap = true;
                        } else if (cap == Capabilities.Energy.ENTITY) {
                            hasEnergyCap = true;
                        }
                    }
                }
            } catch (Throwable t) {
                fieldAccessible = false;
                out.addProperty("registryProbeError", t.getClass().getSimpleName() + ": " + t.getMessage());
            }
        }

        Collections.sort(registered);
        out.addProperty("probeMethod", fieldAccessible ? "neoforge_capability_registry" : "unavailable");
        out.addProperty("hasItemHandler", hasItemCap);
        out.addProperty("hasFluidHandler", hasFluidCap);
        out.addProperty("hasEnergyHandler", hasEnergyCap);
        JsonArray regArr = new JsonArray();
        for (String s : registered) regArr.add(s);
        out.add("registeredCapabilities", regArr);
        return out;
    }

    private static Field resolveProvidersField(Class<?> capClass) {
        try {
            Field f = capClass.getDeclaredField("providers");
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static boolean hasProviderFor(Field field, Object cap, Object key) throws IllegalAccessException {
        Object mapObj = field.get(cap);
        if (mapObj instanceof Map<?, ?> map) {
            Object listObj = map.get(key);
            if (listObj instanceof Collection<?> col) {
                return !col.isEmpty();
            }
            return listObj != null;
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Live Snapshot Builder
    // -------------------------------------------------------------------------

    private static Snapshot buildLiveSnapshot(long startNanos) {
        long timestampMs = System.currentTimeMillis();

        List<ModEntry> mods = collectMods();
        TagBundle blockTags = collectTags("block", BuiltInRegistries.BLOCK);
        TagBundle itemTags = collectTags("item", BuiltInRegistries.ITEM);
        TagBundle fluidTags = collectTags("fluid", BuiltInRegistries.FLUID);
        TagBundle entityTags = collectTags("entity", BuiltInRegistries.ENTITY_TYPE);

        Map<String, List<String>> blockEntityTypesByBlock = collectBlockEntityTypesByBlock();
        Map<String, List<String>> creativeTabsByItem = collectCreativeTabsByItem();

        Map<String, String> itemToBlockId = new HashMap<>();
        List<BlockEntry> blocks = collectBlocks(blockTags.tagsByMemberId(), blockEntityTypesByBlock, itemToBlockId);
        List<ItemEntry> items = collectItems(itemTags.tagsByMemberId(), creativeTabsByItem, itemToBlockId);
        List<FluidEntry> fluids = collectFluids(fluidTags.tagsByMemberId());
        List<EntityEntry> entities = collectEntities(entityTags.tagsByMemberId());
        List<MenuEntry> menus = collectMenus();

        List<TagEntry> allTags = new ArrayList<>(
                blockTags.tags().size() + itemTags.tags().size() + fluidTags.tags().size() + entityTags.tags().size()
        );
        allTags.addAll(blockTags.tags());
        allTags.addAll(itemTags.tags());
        allTags.addAll(fluidTags.tags());
        allTags.addAll(entityTags.tags());

        double durationMs = round2((System.nanoTime() - startNanos) / 1_000_000.0);
        return Snapshot.create(
                timestampMs,
                durationMs,
                mods,
                blocks,
                items,
                fluids,
                entities,
                menus,
                allTags,
                blockTags.membersByTagId(),
                itemTags.membersByTagId(),
                fluidTags.membersByTagId(),
                entityTags.membersByTagId(),
                creativeTabsByItem.size()
        );
    }

    private static List<ModEntry> collectMods() {
        List<ModEntry> out = new ArrayList<>();
        try {
            ModList modList = ModList.get();
            if (modList != null) {
                for (IModInfo info : modList.getMods()) {
                    try {
                        String modId = safeString(info.getModId()).toLowerCase(Locale.ROOT);
                        if (modId.isEmpty()) continue;
                        String displayName = safeString(info.getDisplayName());
                        if (displayName.isEmpty()) displayName = modId;
                        String version = info.getVersion() != null ? info.getVersion().toString() : "unknown";
                        String desc = safeString(info.getDescription()).replaceAll("\\s+", " ").trim();
                        String ns = safeString(info.getNamespace()).toLowerCase(Locale.ROOT);
                        if (ns.isEmpty()) ns = modId;
                        out.add(new ModEntry(modId, displayName, version, desc, ns));
                    } catch (Throwable ignored) {
                    }
                }
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] ModList unavailable during registry indexing: {}", t.toString());
        }
        out.sort(Comparator.comparing(ModEntry::modId));
        return out;
    }

    private static <T> TagBundle collectTags(String kind, Registry<T> registry) {
        Map<String, List<String>> membersByTag = new TreeMap<>();
        Map<String, TreeSet<String>> tagsByMember = new HashMap<>();
        List<TagEntry> entries = new ArrayList<>();

        try {
            List<HolderSet.Named<T>> namedSets = registry.getTags().toList();
            for (HolderSet.Named<T> named : namedSets) {
                try {
                    if (!named.isBound()) continue;
                    Identifier tagLoc = named.key().location();
                    String tagId = tagLoc.toString();
                    TreeSet<String> memberIds = new TreeSet<>();
                    for (Holder<T> holder : named.contents()) {
                        Optional<ResourceKey<T>> keyOpt = holder.unwrapKey();
                        if (keyOpt.isPresent()) {
                            String memberId = keyOpt.get().identifier().toString();
                            memberIds.add(memberId);
                            tagsByMember.computeIfAbsent(memberId, k -> new TreeSet<>()).add(tagId);
                        }
                    }
                    List<String> membersList = List.copyOf(memberIds);
                    membersByTag.put(tagId, membersList);
                    List<String> samples = membersList.size() <= TAG_SAMPLE_LIMIT
                            ? membersList
                            : List.copyOf(membersList.subList(0, TAG_SAMPLE_LIMIT));
                    entries.add(new TagEntry(
                            kind,
                            tagId,
                            tagLoc.getNamespace(),
                            tagLoc.getPath(),
                            membersList.size(),
                            samples
                    ));
                } catch (Throwable ignored) {
                }
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Failed reading {} tags: {}", kind, t.toString());
        }

        entries.sort(Comparator.comparing(TagEntry::id));
        Map<String, List<String>> immutableTagsByMember = new HashMap<>(tagsByMember.size() * 2 + 1);
        for (Map.Entry<String, TreeSet<String>> e : tagsByMember.entrySet()) {
            immutableTagsByMember.put(e.getKey(), List.copyOf(e.getValue()));
        }
        return new TagBundle(entries, membersByTag, immutableTagsByMember);
    }

    private static Map<String, List<String>> collectBlockEntityTypesByBlock() {
        Map<Block, TreeSet<String>> byBlockObj = new HashMap<>();
        try {
            for (Identifier beId : BuiltInRegistries.BLOCK_ENTITY_TYPE.keySet()) {
                try {
                    BlockEntityType<?> beType = BuiltInRegistries.BLOCK_ENTITY_TYPE.getValue(beId);
                    if (beType == null) continue;
                    String beIdStr = beId.toString();
                    for (Block block : beType.getValidBlocks()) {
                        byBlockObj.computeIfAbsent(block, k -> new TreeSet<>()).add(beIdStr);
                    }
                } catch (Throwable ignored) {
                }
            }
        } catch (Throwable ignored) {
        }
        Map<String, List<String>> byBlockId = new HashMap<>(byBlockObj.size() * 2 + 1);
        for (Map.Entry<Block, TreeSet<String>> e : byBlockObj.entrySet()) {
            Identifier bId = BuiltInRegistries.BLOCK.getKey(e.getKey());
            if (bId != null) {
                byBlockId.put(bId.toString(), List.copyOf(e.getValue()));
            }
        }
        return byBlockId;
    }

    private static Map<String, List<String>> collectCreativeTabsByItem() {
        Map<String, LinkedHashSet<String>> map = new HashMap<>();
        try {
            for (Identifier tabKey : BuiltInRegistries.CREATIVE_MODE_TAB.keySet()) {
                try {
                    CreativeModeTab tab = BuiltInRegistries.CREATIVE_MODE_TAB.getValue(tabKey);
                    if (tab == null) continue;
                    CreativeModeTab.Type type = tab.getType();
                    if (type != CreativeModeTab.Type.CATEGORY) continue;

                    String tabName = resolveComponentText(tab.getDisplayName(), tabKey.toString());
                    Collection<ItemStack> displayItems = tab.getDisplayItems();
                    if (displayItems == null || displayItems.isEmpty()) continue;

                    for (ItemStack stack : displayItems) {
                        if (stack == null || stack.isEmpty()) continue;
                        Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
                        if (itemId != null) {
                            map.computeIfAbsent(itemId.toString(), k -> new LinkedHashSet<>()).add(tabName);
                        }
                    }
                } catch (Throwable ignored) {
                    // Some modded tabs throw if queried before world load or off client thread.
                }
            }
        } catch (Throwable ignored) {
        }
        Map<String, List<String>> out = new HashMap<>(map.size() * 2 + 1);
        for (Map.Entry<String, LinkedHashSet<String>> e : map.entrySet()) {
            out.put(e.getKey(), List.copyOf(e.getValue()));
        }
        return out;
    }

    private static List<BlockEntry> collectBlocks(
            Map<String, List<String>> tagsByBlockId,
            Map<String, List<String>> beTypesByBlockId,
            Map<String, String> itemToBlockId
    ) {
        List<BlockEntry> out = new ArrayList<>(BuiltInRegistries.BLOCK.size());
        for (Identifier id : BuiltInRegistries.BLOCK.keySet()) {
            try {
                Block block = BuiltInRegistries.BLOCK.getValue(id);
                if (block == null) continue;
                String idStr = id.toString();
                String descId = safeBlockDescId(block);
                String displayName = safeBlockName(block, id.getPath());
                float hardness = 0.0f;
                try {
                    hardness = block.defaultDestroyTime();
                } catch (Throwable ignored) {
                }
                float resistance = 0.0f;
                try {
                    resistance = block.getExplosionResistance();
                } catch (Throwable ignored) {
                }

                boolean hasBlockEntity = block instanceof EntityBlock;
                Map<String, String> props = new TreeMap<>();
                try {
                    BlockState state = block.defaultBlockState();
                    if (state != null) {
                        hasBlockEntity = hasBlockEntity || state.hasBlockEntity();
                        state.getValues().forEach(pv -> {
                            try {
                                Property<?> prop = pv.property();
                                props.put(prop.getName(), pv.valueName());
                            } catch (Throwable ignored) {
                            }
                        });
                    }
                } catch (Throwable ignored) {
                }

                String itemId = null;
                try {
                    Item asItem = block.asItem();
                    if (asItem != null && asItem != Items.AIR) {
                        Identifier asItemKey = BuiltInRegistries.ITEM.getKey(asItem);
                        if (asItemKey != null) {
                            itemId = asItemKey.toString();
                            itemToBlockId.putIfAbsent(itemId, idStr);
                        }
                    }
                } catch (Throwable ignored) {
                }

                List<String> beTypes = beTypesByBlockId.getOrDefault(idStr, List.of());
                if (!beTypes.isEmpty()) {
                    hasBlockEntity = true;
                }
                List<String> tags = tagsByBlockId.getOrDefault(idStr, List.of());

                out.add(new BlockEntry(
                        idStr,
                        id.getNamespace(),
                        id.getPath(),
                        displayName,
                        descId,
                        hardness,
                        resistance,
                        hasBlockEntity,
                        Collections.unmodifiableMap(new LinkedHashMap<>(props)),
                        beTypes,
                        tags,
                        itemId
                ));
            } catch (Throwable ignored) {
            }
        }
        out.sort(Comparator.comparing(BlockEntry::id));
        return out;
    }

    private static List<ItemEntry> collectItems(
            Map<String, List<String>> tagsByItemId,
            Map<String, List<String>> creativeTabsByItem,
            Map<String, String> itemToBlockId
    ) {
        List<ItemEntry> out = new ArrayList<>(BuiltInRegistries.ITEM.size());
        for (Identifier id : BuiltInRegistries.ITEM.keySet()) {
            try {
                Item item = BuiltInRegistries.ITEM.getValue(id);
                if (item == null) continue;
                String idStr = id.toString();
                String descId = safeItemDescId(item);

                ItemStack stack = null;
                try {
                    stack = item.getDefaultInstance();
                } catch (Throwable ignored) {
                }

                String displayName = safeItemName(item, stack, id.getPath());
                DataComponentMap components = null;
                try {
                    components = item.components();
                } catch (Throwable ignored) {
                }

                int maxStackSize = 64;
                try {
                    maxStackSize = (stack != null && !stack.isEmpty())
                            ? stack.getMaxStackSize()
                            : item.getDefaultMaxStackSize();
                } catch (Throwable ignored) {
                }

                int maxDamage = 0;
                try {
                    if (stack != null && !stack.isEmpty()) {
                        maxDamage = stack.getMaxDamage();
                    } else if (components != null) {
                        Integer md = components.get(DataComponents.MAX_DAMAGE);
                        maxDamage = md != null ? md : 0;
                    }
                } catch (Throwable ignored) {
                }

                boolean edible = false;
                int nutrition = 0;
                float saturation = 0.0f;
                boolean canAlwaysEat = false;
                if (components != null) {
                    try {
                        FoodProperties food = components.get(DataComponents.FOOD);
                        if (food != null) {
                            edible = true;
                            nutrition = food.nutrition();
                            saturation = food.saturation();
                            canAlwaysEat = food.canAlwaysEat();
                        }
                    } catch (Throwable ignored) {
                    }
                }

                boolean isTool = false;
                float defaultMiningSpeed = 0.0f;
                int toolDamagePerBlock = 0;
                int toolRuleCount = 0;
                if (components != null) {
                    try {
                        Tool tool = components.get(DataComponents.TOOL);
                        if (tool != null) {
                            isTool = true;
                            defaultMiningSpeed = tool.defaultMiningSpeed();
                            toolDamagePerBlock = tool.damagePerBlock();
                            toolRuleCount = tool.rules() != null ? tool.rules().size() : 0;
                        }
                    } catch (Throwable ignored) {
                    }
                }

                boolean isWeapon = false;
                boolean isPiercingWeapon = false;
                boolean isKineticWeapon = false;
                int weaponDamagePerAttack = 0;
                float disableBlockingSeconds = 0.0f;
                Double attackDamage = null;
                Double attackSpeed = null;
                if (components != null) {
                    try {
                        Weapon weapon = components.get(DataComponents.WEAPON);
                        if (weapon != null) {
                            isWeapon = true;
                            weaponDamagePerAttack = weapon.itemDamagePerAttack();
                            disableBlockingSeconds = weapon.disableBlockingForSeconds();
                        }
                    } catch (Throwable ignored) {
                    }
                    try {
                        if (components.get(DataComponents.PIERCING_WEAPON) != null) {
                            isWeapon = true;
                            isPiercingWeapon = true;
                        }
                    } catch (Throwable ignored) {
                    }
                    try {
                        if (components.get(DataComponents.KINETIC_WEAPON) != null) {
                            isWeapon = true;
                            isKineticWeapon = true;
                        }
                    } catch (Throwable ignored) {
                    }
                    try {
                        ItemAttributeModifiers attrs = components.get(DataComponents.ATTRIBUTE_MODIFIERS);
                        if (attrs != null) {
                            for (ItemAttributeModifiers.Entry entry : attrs.modifiers()) {
                                if (entry.attribute().is(Attributes.ATTACK_DAMAGE)) {
                                    attackDamage = entry.modifier().amount();
                                    if (entry.modifier().amount() > 0.0) {
                                        isWeapon = true;
                                    }
                                } else if (entry.attribute().is(Attributes.ATTACK_SPEED)) {
                                    attackSpeed = entry.modifier().amount();
                                }
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                }

                String equippableSlot = null;
                if (components != null) {
                    try {
                        Equippable equippable = components.get(DataComponents.EQUIPPABLE);
                        if (equippable != null && equippable.slot() != null) {
                            equippableSlot = equippable.slot().getName();
                        }
                    } catch (Throwable ignored) {
                    }
                }

                List<String> tags = tagsByItemId.getOrDefault(idStr, List.of());
                List<String> tabs = creativeTabsByItem.getOrDefault(idStr, List.of());
                String blockId = itemToBlockId.get(idStr);

                out.add(new ItemEntry(
                        idStr,
                        id.getNamespace(),
                        id.getPath(),
                        displayName,
                        descId,
                        maxStackSize,
                        maxDamage,
                        tags,
                        tabs,
                        edible,
                        nutrition,
                        saturation,
                        canAlwaysEat,
                        isTool,
                        defaultMiningSpeed,
                        toolDamagePerBlock,
                        toolRuleCount,
                        isWeapon,
                        isPiercingWeapon,
                        isKineticWeapon,
                        weaponDamagePerAttack,
                        disableBlockingSeconds,
                        attackDamage,
                        attackSpeed,
                        equippableSlot,
                        blockId
                ));
            } catch (Throwable ignored) {
            }
        }
        out.sort(Comparator.comparing(ItemEntry::id));
        return out;
    }

    private static List<FluidEntry> collectFluids(Map<String, List<String>> tagsByFluidId) {
        List<FluidEntry> out = new ArrayList<>(BuiltInRegistries.FLUID.size());
        for (Identifier id : BuiltInRegistries.FLUID.keySet()) {
            try {
                Fluid fluid = BuiltInRegistries.FLUID.getValue(id);
                if (fluid == null) continue;
                String idStr = id.toString();
                String bucketItemId = null;
                try {
                    ResourceKey<Item> bucketKey = fluid.getBucket();
                    if (bucketKey != null) {
                        String bk = bucketKey.identifier().toString();
                        if (!"minecraft:air".equals(bk)) {
                            bucketItemId = bk;
                        }
                    }
                } catch (Throwable ignored) {
                }
                boolean isSource = false;
                try {
                    isSource = fluid.isSource(fluid.defaultFluidState());
                } catch (Throwable ignored) {
                }
                List<String> tags = tagsByFluidId.getOrDefault(idStr, List.of());
                out.add(new FluidEntry(idStr, id.getNamespace(), id.getPath(), bucketItemId, isSource, tags));
            } catch (Throwable ignored) {
            }
        }
        out.sort(Comparator.comparing(FluidEntry::id));
        return out;
    }

    private static List<EntityEntry> collectEntities(Map<String, List<String>> tagsByEntityId) {
        List<EntityEntry> out = new ArrayList<>(BuiltInRegistries.ENTITY_TYPE.size());
        for (Identifier id : BuiltInRegistries.ENTITY_TYPE.keySet()) {
            try {
                EntityType<?> entityType = BuiltInRegistries.ENTITY_TYPE.getValue(id);
                if (entityType == null) continue;
                String idStr = id.toString();
                String descId = "";
                try {
                    descId = safeString(entityType.getDescriptionId());
                } catch (Throwable ignored) {
                }
                String displayName = prettifyPath(id.getPath());
                try {
                    displayName = resolveComponentText(entityType.getDescription(), displayName);
                } catch (Throwable ignored) {
                }
                String category = "misc";
                boolean friendly = false;
                try {
                    MobCategory mc = entityType.getCategory();
                    if (mc != null) {
                        category = mc.getName();
                        friendly = mc.isFriendly();
                    }
                } catch (Throwable ignored) {
                }
                boolean canSummon = false;
                try {
                    canSummon = entityType.canSummon();
                } catch (Throwable ignored) {
                }
                float width = 0.0f;
                float height = 0.0f;
                float eyeHeight = 0.0f;
                boolean fixed = false;
                try {
                    EntityDimensions dims = entityType.getDimensions();
                    if (dims != null) {
                        width = dims.width();
                        height = dims.height();
                        eyeHeight = dims.eyeHeight();
                        fixed = dims.fixed();
                    }
                } catch (Throwable ignored) {
                }
                List<String> tags = tagsByEntityId.getOrDefault(idStr, List.of());
                out.add(new EntityEntry(
                        idStr,
                        id.getNamespace(),
                        id.getPath(),
                        displayName,
                        descId,
                        category,
                        friendly,
                        canSummon,
                        width,
                        height,
                        eyeHeight,
                        fixed,
                        tags
                ));
            } catch (Throwable ignored) {
            }
        }
        out.sort(Comparator.comparing(EntityEntry::id));
        return out;
    }

    private static List<MenuEntry> collectMenus() {
        List<MenuEntry> out = new ArrayList<>(BuiltInRegistries.MENU.size());
        for (Identifier id : BuiltInRegistries.MENU.keySet()) {
            try {
                MenuType<?> menu = BuiltInRegistries.MENU.getValue(id);
                if (menu == null) continue;
                out.add(new MenuEntry(id.toString(), id.getNamespace(), id.getPath()));
            } catch (Throwable ignored) {
            }
        }
        out.sort(Comparator.comparing(MenuEntry::id));
        return out;
    }

    // -------------------------------------------------------------------------
    // Pure Static Search & Ranking Engine (unit-testable without MC runtime)
    // -------------------------------------------------------------------------

    public static SearchResult searchSnapshot(
            Snapshot snap,
            String rawQuery,
            String rawType,
            String rawModId,
            int rawLimit
    ) {
        String type = normalizeType(rawType);
        int limit = clamp(rawLimit, 1, MAX_SEARCH_LIMIT);

        String explicitMod = rawModId == null ? "" : rawModId.trim().toLowerCase(Locale.ROOT);
        List<String> rawTokens = tokenizeQuery(normalizeQuery(rawQuery));
        List<String> queryTokens = new ArrayList<>(rawTokens.size());
        List<String> tagTokens = new ArrayList<>();
        String derivedMod = explicitMod;

        for (String tok : rawTokens) {
            if (tok.startsWith("@") && tok.length() > 1) {
                if (derivedMod.isEmpty()) {
                    derivedMod = tok.substring(1);
                }
            } else if (tok.startsWith("#") && tok.length() > 1) {
                tagTokens.add(tok.substring(1));
            } else {
                queryTokens.add(tok);
            }
        }

        String reconstructedQuery = String.join(" ", queryTokens);
        List<SearchHit> hits = new ArrayList<>();

        if ("all".equals(type) || "mod".equals(type)) {
            if (tagTokens.isEmpty()) {
                for (ModEntry mod : snap.mods()) {
                    if (!derivedMod.isEmpty() && !mod.modId().equals(derivedMod) && !mod.namespace().equals(derivedMod)) {
                        continue;
                    }
                    int score = scoreMod(mod, reconstructedQuery, queryTokens);
                    if (score > 0 || (reconstructedQuery.isEmpty() && (!derivedMod.isEmpty() || "mod".equals(type)))) {
                        hits.add(new SearchHit("mod", mod.modId(), mod.displayName(), mod.modId(),
                                Math.max(score, 1), mod, null, null, null, null, null, null));
                    }
                }
            }
        }

        if ("all".equals(type) || "block".equals(type)) {
            List<BlockEntry> pool = derivedMod.isEmpty()
                    ? snap.blocks()
                    : snap.blocksByMod().getOrDefault(derivedMod, List.of());
            for (BlockEntry b : pool) {
                int score = scoreRegistryEntry(b.id(), b.namespace(), b.path(), b.displayName(), b.tags(),
                        reconstructedQuery, queryTokens, tagTokens, null);
                if (score > 0) {
                    hits.add(new SearchHit("block", b.id(), b.displayName(), b.namespace(),
                            score, null, b, null, null, null, null, null));
                }
            }
        }

        if ("all".equals(type) || "item".equals(type)) {
            List<ItemEntry> pool = derivedMod.isEmpty()
                    ? snap.items()
                    : snap.itemsByMod().getOrDefault(derivedMod, List.of());
            for (ItemEntry it : pool) {
                int score = scoreRegistryEntry(it.id(), it.namespace(), it.path(), it.displayName(), it.tags(),
                        reconstructedQuery, queryTokens, tagTokens, null);
                if (score > 0) {
                    hits.add(new SearchHit("item", it.id(), it.displayName(), it.namespace(),
                            score, null, null, it, null, null, null, null));
                }
            }
        }

        if ("all".equals(type) || "fluid".equals(type)) {
            List<FluidEntry> pool = derivedMod.isEmpty()
                    ? snap.fluids()
                    : snap.fluidsByMod().getOrDefault(derivedMod, List.of());
            for (FluidEntry fl : pool) {
                String extra = fl.bucketItemId() != null ? fl.bucketItemId() : null;
                int score = scoreRegistryEntry(fl.id(), fl.namespace(), fl.path(), prettifyPath(fl.path()), fl.tags(),
                        reconstructedQuery, queryTokens, tagTokens, extra);
                if (score > 0) {
                    hits.add(new SearchHit("fluid", fl.id(), prettifyPath(fl.path()), fl.namespace(),
                            score, null, null, null, fl, null, null, null));
                }
            }
        }

        if ("all".equals(type) || "entity".equals(type)) {
            List<EntityEntry> pool = derivedMod.isEmpty()
                    ? snap.entities()
                    : snap.entitiesByMod().getOrDefault(derivedMod, List.of());
            for (EntityEntry en : pool) {
                int score = scoreRegistryEntry(en.id(), en.namespace(), en.path(), en.displayName(), en.tags(),
                        reconstructedQuery, queryTokens, tagTokens, en.category());
                if (score > 0) {
                    hits.add(new SearchHit("entity", en.id(), en.displayName(), en.namespace(),
                            score, null, null, null, null, en, null, null));
                }
            }
        }

        if ("all".equals(type) || "menu".equals(type)) {
            if (tagTokens.isEmpty()) {
                List<MenuEntry> pool = derivedMod.isEmpty()
                        ? snap.menus()
                        : snap.menusByMod().getOrDefault(derivedMod, List.of());
                for (MenuEntry mn : pool) {
                    int score = scoreRegistryEntry(mn.id(), mn.namespace(), mn.path(), prettifyPath(mn.path()), List.of(),
                            reconstructedQuery, queryTokens, tagTokens, null);
                    if (score > 0) {
                        hits.add(new SearchHit("menu", mn.id(), prettifyPath(mn.path()), mn.namespace(),
                                score, null, null, null, null, null, mn, null));
                    }
                }
            }
        }

        if ("all".equals(type) || "tag".equals(type)) {
            List<TagEntry> pool = selectTags(snap, "all", derivedMod);
            List<String> combinedTagTokens = new ArrayList<>(queryTokens.size() + tagTokens.size());
            combinedTagTokens.addAll(queryTokens);
            combinedTagTokens.addAll(tagTokens);
            String combinedTagQuery = String.join(" ", combinedTagTokens);
            for (TagEntry tg : pool) {
                int score = scoreTag(tg, combinedTagQuery, combinedTagTokens);
                if (score > 0 || (combinedTagTokens.isEmpty() && (!derivedMod.isEmpty() || "tag".equals(type)))) {
                    hits.add(new SearchHit("tag", tg.id(), "#" + tg.id() + " (" + tg.kind() + ")", tg.namespace(),
                            Math.max(score, 1), null, null, null, null, null, null, tg));
                }
            }
        }

        hits.sort((a, b) -> {
            int cmp = Integer.compare(b.score(), a.score());
            if (cmp != 0) return cmp;
            cmp = Integer.compare(kindPriority(a.kind()), kindPriority(b.kind()));
            if (cmp != 0) return cmp;
            cmp = Integer.compare(a.id().length(), b.id().length());
            if (cmp != 0) return cmp;
            return a.id().compareTo(b.id());
        });

        int totalMatches = hits.size();
        List<SearchHit> top = totalMatches <= limit ? hits : List.copyOf(hits.subList(0, limit));
        return new SearchResult(derivedMod, totalMatches, top);
    }

    public static int scoreMod(ModEntry mod, String query, List<String> tokens) {
        if (tokens.isEmpty()) {
            return 1;
        }
        String idL = mod.modId().toLowerCase(Locale.ROOT);
        String nsL = mod.namespace().toLowerCase(Locale.ROOT);
        String nameL = mod.displayName().toLowerCase(Locale.ROOT);
        String descL = mod.description().toLowerCase(Locale.ROOT);

        int score = 0;
        if (query.equals(idL) || query.equals(nsL)) score += 1000;
        else if (query.equals(nameL)) score += 800;
        else if (idL.startsWith(query)) score += 350;
        else if (nameL.startsWith(query)) score += 300;

        for (String tok : tokens) {
            int tokScore = 0;
            if (idL.equals(tok) || nsL.equals(tok)) tokScore = 250;
            else if (idL.startsWith(tok) || nsL.startsWith(tok)) tokScore = 130;
            else if (hasWordExact(nameL, tok)) tokScore = 120;
            else if (hasWordPrefix(nameL, tok)) tokScore = 80;
            else if (idL.contains(tok) || nsL.contains(tok)) tokScore = 60;
            else if (nameL.contains(tok)) tokScore = 45;
            else if (descL.contains(tok)) tokScore = 15;
            if (tokScore == 0) return 0;
            score += tokScore;
        }
        return score;
    }

    public static int scoreRegistryEntry(
            String id,
            String namespace,
            String path,
            String displayName,
            List<String> tags,
            String query,
            List<String> tokens,
            List<String> tagTokens,
            String extraHint
    ) {
        if (tokens.isEmpty() && tagTokens.isEmpty()) {
            return 1;
        }
        String idL = id.toLowerCase(Locale.ROOT);
        String nsL = namespace.toLowerCase(Locale.ROOT);
        String pathL = path.toLowerCase(Locale.ROOT);
        String nameL = displayName != null ? displayName.toLowerCase(Locale.ROOT) : "";
        String extraL = extraHint != null ? extraHint.toLowerCase(Locale.ROOT) : "";

        int score = 0;
        for (String tt : tagTokens) {
            int tagScore = matchTags(tags, tt);
            if (tagScore == 0) return 0;
            score += tagScore;
        }

        if (!query.isEmpty()) {
            if (query.equals(idL)) score += 1000;
            else if (query.equals(pathL)) score += 700;
            else if (!nameL.isEmpty() && query.equals(nameL)) score += 650;
            else if (pathL.startsWith(query)) score += 350;
            else if (!nameL.isEmpty() && nameL.startsWith(query)) score += 300;
            else if (nsL.equals(query)) score += 200;
            else if (nsL.startsWith(query)) score += 120;
        }

        for (String tok : tokens) {
            int tokScore = 0;
            if (tok.contains(":")) {
                if (idL.equals(tok)) tokScore = 500;
                else if (idL.contains(tok)) tokScore = 180;
                else {
                    int tagScore = matchTags(tags, tok);
                    if (tagScore > 0) tokScore = tagScore;
                }
            } else {
                if (hasSegmentExact(pathL, tok)) tokScore = 120;
                else if (!nameL.isEmpty() && hasWordExact(nameL, tok)) tokScore = 110;
                else if (hasSegmentPrefix(pathL, tok) || (!nameL.isEmpty() && hasWordPrefix(nameL, tok))) tokScore = 75;
                else if (pathL.contains(tok)) tokScore = 50;
                else if (!nameL.isEmpty() && nameL.contains(tok)) tokScore = 45;
                else if (nsL.equals(tok)) tokScore = 40;
                else if (nsL.contains(tok)) tokScore = 25;
                else if (!extraL.isEmpty() && extraL.contains(tok)) tokScore = 20;
                else {
                    int tagScore = matchTags(tags, tok);
                    if (tagScore > 0) tokScore = Math.min(tagScore, 90);
                }
            }
            if (tokScore == 0) return 0;
            score += tokScore;
        }
        return score;
    }

    public static int scoreTag(TagEntry tag, String query, List<String> tokens) {
        if (tokens.isEmpty()) {
            return 1;
        }
        String idL = tag.id().toLowerCase(Locale.ROOT);
        String nsL = tag.namespace().toLowerCase(Locale.ROOT);
        String pathL = tag.path().toLowerCase(Locale.ROOT);

        int score = 0;
        if (query.equals(idL)) score += 900;
        else if (query.equals(pathL)) score += 550;
        else if (pathL.startsWith(query)) score += 260;

        for (String tok : tokens) {
            int tokScore = 0;
            if (idL.equals(tok)) tokScore = 500;
            else if (hasSegmentExact(pathL, tok)) tokScore = 120;
            else if (hasSegmentPrefix(pathL, tok)) tokScore = 75;
            else if (idL.contains(tok)) tokScore = 55;
            else if (nsL.contains(tok)) tokScore = 25;
            if (tokScore == 0) return 0;
            score += tokScore;
        }
        return score;
    }

    private static int matchTags(List<String> tags, String queryTag) {
        if (tags == null || tags.isEmpty()) return 0;
        int best = 0;
        for (String t : tags) {
            String tl = t.toLowerCase(Locale.ROOT);
            if (tl.equals(queryTag)) {
                return 250;
            }
            int colon = tl.indexOf(':');
            String pathPart = colon >= 0 ? tl.substring(colon + 1) : tl;
            if (pathPart.equals(queryTag)) {
                best = Math.max(best, 180);
            } else if (tl.contains(queryTag)) {
                best = Math.max(best, 90);
            }
        }
        return best;
    }

    private static List<TagEntry> selectTags(Snapshot snap, String kind, String modId) {
        List<TagEntry> pool = modId == null || modId.isEmpty()
                ? snap.allTags()
                : snap.tagsByMod().getOrDefault(modId, List.of());
        if ("all".equals(kind)) {
            return pool;
        }
        List<TagEntry> filtered = new ArrayList<>();
        for (TagEntry t : pool) {
            if (t.kind().equals(kind)) {
                filtered.add(t);
            }
        }
        return filtered;
    }

    // -------------------------------------------------------------------------
    // JSON Serializers
    // -------------------------------------------------------------------------

    private JsonObject describeMod(ModEntry mod, Snapshot snap) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("id", mod.modId());
        out.addProperty("kind", "mod");
        out.addProperty("found", true);
        out.add("details", modToJson(mod, snap, true));
        return out;
    }

    private static JsonObject notFound(String id, String kind) {
        JsonObject err = JsonUtil.err("NOT_FOUND", "No " + kind + " entry found for '" + id + "'");
        err.addProperty("id", id);
        err.addProperty("kind", kind);
        err.addProperty("found", false);
        return err;
    }

    private static JsonObject countsToJson(Snapshot snap) {
        JsonObject counts = new JsonObject();
        counts.addProperty("mods", snap.mods().size());
        counts.addProperty("blocks", snap.blocks().size());
        counts.addProperty("items", snap.items().size());
        counts.addProperty("fluids", snap.fluids().size());
        counts.addProperty("entities", snap.entities().size());
        counts.addProperty("menus", snap.menus().size());
        counts.addProperty("tags", snap.allTags().size());
        counts.addProperty("blockTags", snap.blockMembersByTag().size());
        counts.addProperty("itemTags", snap.itemMembersByTag().size());
        counts.addProperty("fluidTags", snap.fluidMembersByTag().size());
        counts.addProperty("entityTags", snap.entityMembersByTag().size());
        counts.addProperty("edibleItems", snap.edibleItemsCount());
        counts.addProperty("toolItems", snap.toolItemsCount());
        counts.addProperty("weaponItems", snap.weaponItemsCount());
        counts.addProperty("blockEntityBlocks", snap.blockEntityBlocksCount());
        counts.addProperty("creativeTabLinks", snap.creativeTabLinkedItems());
        return counts;
    }

    private static JsonObject modToJson(ModEntry mod, Snapshot snap, boolean verbose) {
        JsonObject o = new JsonObject();
        o.addProperty("modId", mod.modId());
        o.addProperty("displayName", mod.displayName());
        o.addProperty("version", mod.version());
        o.addProperty("namespace", mod.namespace());
        if (!mod.description().isEmpty()) {
            o.addProperty("description", mod.description());
        }
        JsonObject counts = new JsonObject();
        counts.addProperty("blocks", snap.blocksByMod().getOrDefault(mod.modId(), List.of()).size());
        counts.addProperty("items", snap.itemsByMod().getOrDefault(mod.modId(), List.of()).size());
        counts.addProperty("fluids", snap.fluidsByMod().getOrDefault(mod.modId(), List.of()).size());
        counts.addProperty("entities", snap.entitiesByMod().getOrDefault(mod.modId(), List.of()).size());
        counts.addProperty("menus", snap.menusByMod().getOrDefault(mod.modId(), List.of()).size());
        if (verbose) {
            counts.addProperty("tags", snap.tagsByMod().getOrDefault(mod.modId(), List.of()).size());
        }
        o.add("counts", counts);
        return o;
    }

    private static JsonObject blockToJson(BlockEntry b, boolean verbose) {
        JsonObject o = new JsonObject();
        o.addProperty("id", b.id());
        o.addProperty("modId", b.namespace());
        o.addProperty("displayName", b.displayName());
        o.addProperty("hardness", round3(b.hardness()));
        o.addProperty("explosionResistance", round3(b.explosionResistance()));
        o.addProperty("hasBlockEntity", b.hasBlockEntity());
        if (b.itemId() != null) {
            o.addProperty("itemId", b.itemId());
        }
        if (verbose) {
            o.addProperty("descriptionId", b.descriptionId());
            JsonObject props = new JsonObject();
            for (Map.Entry<String, String> e : b.defaultStateProperties().entrySet()) {
                props.addProperty(e.getKey(), e.getValue());
            }
            o.add("defaultStateProperties", props);
            if (!b.blockEntityTypes().isEmpty()) {
                o.add("blockEntityTypes", stringListToJson(b.blockEntityTypes()));
            }
            o.add("tags", stringListToJson(b.tags()));
        }
        return o;
    }

    private static JsonObject itemToJson(ItemEntry it, boolean verbose) {
        JsonObject o = new JsonObject();
        o.addProperty("id", it.id());
        o.addProperty("modId", it.namespace());
        o.addProperty("displayName", it.displayName());
        o.addProperty("maxStackSize", it.maxStackSize());
        o.addProperty("maxDamage", it.maxDamage());
        if (it.edible()) {
            JsonObject food = new JsonObject();
            food.addProperty("nutrition", it.nutrition());
            food.addProperty("saturation", round3(it.saturation()));
            food.addProperty("canAlwaysEat", it.canAlwaysEat());
            o.add("food", food);
        }
        if (it.isTool()) {
            JsonObject tool = new JsonObject();
            tool.addProperty("defaultMiningSpeed", round3(it.defaultMiningSpeed()));
            tool.addProperty("damagePerBlock", it.toolDamagePerBlock());
            tool.addProperty("ruleCount", it.toolRuleCount());
            o.add("tool", tool);
        }
        if (it.isWeapon()) {
            JsonObject weapon = new JsonObject();
            if (it.attackDamage() != null) weapon.addProperty("attackDamage", round3(it.attackDamage()));
            if (it.attackSpeed() != null) weapon.addProperty("attackSpeed", round3(it.attackSpeed()));
            if (it.weaponDamagePerAttack() > 0) weapon.addProperty("damagePerAttack", it.weaponDamagePerAttack());
            if (it.disableBlockingSeconds() > 0.0f) weapon.addProperty("disableBlockingSeconds", round3(it.disableBlockingSeconds()));
            if (it.isPiercingWeapon()) weapon.addProperty("piercing", true);
            if (it.isKineticWeapon()) weapon.addProperty("kinetic", true);
            o.add("weapon", weapon);
        }
        if (it.equippableSlot() != null) {
            o.addProperty("equippableSlot", it.equippableSlot());
        }
        if (it.blockId() != null) {
            o.addProperty("blockId", it.blockId());
        }
        if (!it.creativeTabs().isEmpty()) {
            o.add("creativeTabs", stringListToJson(it.creativeTabs()));
        }
        if (verbose) {
            o.addProperty("descriptionId", it.descriptionId());
            o.add("tags", stringListToJson(it.tags()));
        }
        return o;
    }

    private static JsonObject fluidToJson(FluidEntry fl, boolean verbose) {
        JsonObject o = new JsonObject();
        o.addProperty("id", fl.id());
        o.addProperty("modId", fl.namespace());
        o.addProperty("source", fl.source());
        if (fl.bucketItemId() != null) {
            o.addProperty("bucketItemId", fl.bucketItemId());
        }
        if (verbose) {
            o.add("tags", stringListToJson(fl.tags()));
        }
        return o;
    }

    private static JsonObject entityToJson(EntityEntry en, boolean verbose) {
        JsonObject o = new JsonObject();
        o.addProperty("id", en.id());
        o.addProperty("modId", en.namespace());
        o.addProperty("displayName", en.displayName());
        o.addProperty("category", en.category());
        o.addProperty("friendly", en.friendly());
        o.addProperty("canSummon", en.canSummon());
        JsonObject dims = new JsonObject();
        dims.addProperty("width", round3(en.width()));
        dims.addProperty("height", round3(en.height()));
        dims.addProperty("eyeHeight", round3(en.eyeHeight()));
        dims.addProperty("fixed", en.fixed());
        o.add("dimensions", dims);
        if (verbose) {
            o.addProperty("descriptionId", en.descriptionId());
            o.add("tags", stringListToJson(en.tags()));
        }
        return o;
    }

    private static JsonObject menuToJson(MenuEntry mn) {
        JsonObject o = new JsonObject();
        o.addProperty("id", mn.id());
        o.addProperty("modId", mn.namespace());
        o.addProperty("path", mn.path());
        return o;
    }

    private static JsonObject tagToJson(TagEntry t, Snapshot snap, int memberLimit, boolean fullMembers) {
        JsonObject o = new JsonObject();
        o.addProperty("kind", t.kind());
        o.addProperty("id", t.id());
        o.addProperty("memberCount", t.memberCount());
        if (fullMembers) {
            List<String> allMembers = switch (t.kind()) {
                case "block" -> snap.blockMembersByTag().getOrDefault(t.id(), List.of());
                case "item" -> snap.itemMembersByTag().getOrDefault(t.id(), List.of());
                case "fluid" -> snap.fluidMembersByTag().getOrDefault(t.id(), List.of());
                case "entity" -> snap.entityMembersByTag().getOrDefault(t.id(), List.of());
                default -> t.sampleMembers();
            };
            int n = Math.min(memberLimit, allMembers.size());
            o.add("members", stringListToJson(allMembers.subList(0, n)));
            o.addProperty("truncated", n < allMembers.size());
        } else {
            o.add("sampleMembers", stringListToJson(t.sampleMembers()));
        }
        return o;
    }

    private static JsonObject hitToJson(SearchHit hit, boolean includeTags) {
        JsonObject o = new JsonObject();
        o.addProperty("kind", hit.kind());
        o.addProperty("id", hit.id());
        o.addProperty("displayName", hit.displayName());
        o.addProperty("modId", hit.modId());
        o.addProperty("score", hit.score());
        switch (hit.kind()) {
            case "mod" -> {
                if (hit.mod() != null) {
                    o.addProperty("version", hit.mod().version());
                }
            }
            case "block" -> {
                BlockEntry b = hit.block();
                if (b != null) {
                    o.addProperty("hardness", round3(b.hardness()));
                    o.addProperty("hasBlockEntity", b.hasBlockEntity());
                    if (b.itemId() != null) o.addProperty("itemId", b.itemId());
                    if (includeTags) o.add("tags", stringListToJson(b.tags()));
                }
            }
            case "item" -> {
                ItemEntry it = hit.item();
                if (it != null) {
                    o.addProperty("maxStackSize", it.maxStackSize());
                    if (it.maxDamage() > 0) o.addProperty("maxDamage", it.maxDamage());
                    if (it.edible()) o.addProperty("nutrition", it.nutrition());
                    if (it.isTool()) o.addProperty("tool", true);
                    if (it.isWeapon()) o.addProperty("weapon", true);
                    if (it.blockId() != null) o.addProperty("blockId", it.blockId());
                    if (includeTags) o.add("tags", stringListToJson(it.tags()));
                }
            }
            case "fluid" -> {
                FluidEntry fl = hit.fluid();
                if (fl != null) {
                    o.addProperty("source", fl.source());
                    if (fl.bucketItemId() != null) o.addProperty("bucketItemId", fl.bucketItemId());
                    if (includeTags) o.add("tags", stringListToJson(fl.tags()));
                }
            }
            case "entity" -> {
                EntityEntry en = hit.entity();
                if (en != null) {
                    o.addProperty("category", en.category());
                    o.addProperty("canSummon", en.canSummon());
                    if (includeTags) o.add("tags", stringListToJson(en.tags()));
                }
            }
            case "tag" -> {
                TagEntry tg = hit.tag();
                if (tg != null) {
                    o.addProperty("tagKind", tg.kind());
                    o.addProperty("memberCount", tg.memberCount());
                }
            }
            default -> {
            }
        }
        return o;
    }

    private static JsonArray stringListToJson(List<String> list) {
        JsonArray arr = new JsonArray();
        for (String s : list) {
            arr.add(s);
        }
        return arr;
    }

    // -------------------------------------------------------------------------
    // Utility Helpers
    // -------------------------------------------------------------------------

    private static String safeBlockName(Block block, String pathFallback) {
        try {
            return resolveComponentText(block.getName(), prettifyPath(pathFallback));
        } catch (Throwable ignored) {
            return prettifyPath(pathFallback);
        }
    }

    private static String safeBlockDescId(Block block) {
        try {
            return safeString(block.getDescriptionId());
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static String safeItemName(Item item, ItemStack stack, String pathFallback) {
        try {
            if (stack != null && !stack.isEmpty()) {
                return resolveComponentText(stack.getHoverName(), prettifyPath(pathFallback));
            }
            return resolveComponentText(item.getName(ItemStack.EMPTY), prettifyPath(pathFallback));
        } catch (Throwable ignored) {
            return prettifyPath(pathFallback);
        }
    }

    private static String safeItemDescId(Item item) {
        try {
            return safeString(item.getDescriptionId());
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static String resolveComponentText(Component component, String fallback) {
        if (component == null) {
            return fallback;
        }
        String text = component.getString();
        return (text == null || text.isBlank()) ? fallback : text;
    }

    public static String prettifyPath(String path) {
        if (path == null || path.isBlank()) {
            return "";
        }
        String normalized = path.replace('/', ' ').replace('_', ' ').replace('-', ' ').trim();
        if (normalized.isEmpty()) {
            return path;
        }
        StringBuilder sb = new StringBuilder(normalized.length());
        boolean capNext = true;
        for (int i = 0; i < normalized.length(); i++) {
            char c = normalized.charAt(i);
            if (Character.isWhitespace(c)) {
                sb.append(' ');
                capNext = true;
            } else if (capNext) {
                sb.append(Character.toUpperCase(c));
                capNext = false;
            } else {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private static String normalizeType(String raw) {
        if (raw == null || raw.isBlank()) return "all";
        return switch (raw.trim().toLowerCase(Locale.ROOT)) {
            case "mod", "mods" -> "mod";
            case "block", "blocks" -> "block";
            case "item", "items" -> "item";
            case "fluid", "fluids" -> "fluid";
            case "entity", "entities", "mob", "mobs" -> "entity";
            case "menu", "menus", "gui", "container" -> "menu";
            case "tag", "tags" -> "tag";
            case "auto" -> "auto";
            default -> "all";
        };
    }

    private static String normalizeQuery(String raw) {
        return raw == null ? "" : raw.trim().toLowerCase(Locale.ROOT);
    }

    private static String stripLeadingHash(String s) {
        return s.startsWith("#") ? s.substring(1) : s;
    }

    private static List<String> tokenizeQuery(String normalized) {
        if (normalized == null || normalized.isBlank()) {
            return List.of();
        }
        String[] parts = normalized.split("\\s+");
        List<String> out = new ArrayList<>(parts.length);
        for (String p : parts) {
            if (!p.isEmpty()) {
                out.add(p);
            }
        }
        return out;
    }

    private static boolean hasSegmentExact(String path, String token) {
        int start = 0;
        int len = path.length();
        while (start < len) {
            int end = start;
            while (end < len && isWordChar(path.charAt(end))) {
                end++;
            }
            if (end > start && end - start == token.length() && path.regionMatches(start, token, 0, token.length())) {
                return true;
            }
            start = end + 1;
        }
        return false;
    }

    private static boolean hasSegmentPrefix(String path, String token) {
        int start = 0;
        int len = path.length();
        while (start < len) {
            int end = start;
            while (end < len && isWordChar(path.charAt(end))) {
                end++;
            }
            if (end - start >= token.length() && path.regionMatches(start, token, 0, token.length())) {
                return true;
            }
            start = end + 1;
        }
        return false;
    }

    private static boolean hasWordExact(String text, String token) {
        return hasSegmentExact(text, token);
    }

    private static boolean hasWordPrefix(String text, String token) {
        return hasSegmentPrefix(text, token);
    }

    private static boolean isWordChar(char c) {
        return Character.isLetterOrDigit(c);
    }

    private static int kindPriority(String kind) {
        return switch (kind) {
            case "item" -> 0;
            case "block" -> 1;
            case "mod" -> 2;
            case "fluid" -> 3;
            case "entity" -> 4;
            case "menu" -> 5;
            case "tag" -> 6;
            default -> 7;
        };
    }

    private static String safeString(String s) {
        return s == null ? "" : s;
    }

    private static int clamp(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static double round3(double v) {
        if (!Double.isFinite(v)) return 0.0;
        return Math.round(v * 1000.0) / 1000.0;
    }

    // -------------------------------------------------------------------------
    // Immutable Snapshot & Record Types
    // -------------------------------------------------------------------------

    private record TagBundle(
            List<TagEntry> tags,
            Map<String, List<String>> membersByTagId,
            Map<String, List<String>> tagsByMemberId
    ) {
    }

    private record ScoredMod(ModEntry mod, int score) {
    }

    private record ScoredTag(TagEntry tag, int score) {
    }

    public record ModEntry(
            String modId,
            String displayName,
            String version,
            String description,
            String namespace
    ) {
    }

    public record BlockEntry(
            String id,
            String namespace,
            String path,
            String displayName,
            String descriptionId,
            float hardness,
            float explosionResistance,
            boolean hasBlockEntity,
            Map<String, String> defaultStateProperties,
            List<String> blockEntityTypes,
            List<String> tags,
            String itemId
    ) {
    }

    public record ItemEntry(
            String id,
            String namespace,
            String path,
            String displayName,
            String descriptionId,
            int maxStackSize,
            int maxDamage,
            List<String> tags,
            List<String> creativeTabs,
            boolean edible,
            int nutrition,
            float saturation,
            boolean canAlwaysEat,
            boolean isTool,
            float defaultMiningSpeed,
            int toolDamagePerBlock,
            int toolRuleCount,
            boolean isWeapon,
            boolean isPiercingWeapon,
            boolean isKineticWeapon,
            int weaponDamagePerAttack,
            float disableBlockingSeconds,
            Double attackDamage,
            Double attackSpeed,
            String equippableSlot,
            String blockId
    ) {
    }

    public record FluidEntry(
            String id,
            String namespace,
            String path,
            String bucketItemId,
            boolean source,
            List<String> tags
    ) {
    }

    public record EntityEntry(
            String id,
            String namespace,
            String path,
            String displayName,
            String descriptionId,
            String category,
            boolean friendly,
            boolean canSummon,
            float width,
            float height,
            float eyeHeight,
            boolean fixed,
            List<String> tags
    ) {
    }

    public record MenuEntry(
            String id,
            String namespace,
            String path
    ) {
    }

    public record TagEntry(
            String kind,
            String id,
            String namespace,
            String path,
            int memberCount,
            List<String> sampleMembers
    ) {
    }

    public record SearchHit(
            String kind,
            String id,
            String displayName,
            String modId,
            int score,
            ModEntry mod,
            BlockEntry block,
            ItemEntry item,
            FluidEntry fluid,
            EntityEntry entity,
            MenuEntry menu,
            TagEntry tag
    ) {
    }

    public record SearchResult(
            String effectiveModId,
            int totalMatches,
            List<SearchHit> hits
    ) {
    }

    public record Snapshot(
            long buildTimestampMs,
            double buildDurationMs,
            List<ModEntry> mods,
            Map<String, ModEntry> modsById,
            List<BlockEntry> blocks,
            Map<String, BlockEntry> blocksById,
            Map<String, List<BlockEntry>> blocksByMod,
            List<ItemEntry> items,
            Map<String, ItemEntry> itemsById,
            Map<String, List<ItemEntry>> itemsByMod,
            List<FluidEntry> fluids,
            Map<String, FluidEntry> fluidsById,
            Map<String, List<FluidEntry>> fluidsByMod,
            List<EntityEntry> entities,
            Map<String, EntityEntry> entitiesById,
            Map<String, List<EntityEntry>> entitiesByMod,
            List<MenuEntry> menus,
            Map<String, MenuEntry> menusById,
            Map<String, List<MenuEntry>> menusByMod,
            List<TagEntry> allTags,
            Map<String, List<TagEntry>> tagsById,
            Map<String, List<TagEntry>> tagsByMod,
            Map<String, List<String>> blockMembersByTag,
            Map<String, List<String>> itemMembersByTag,
            Map<String, List<String>> fluidMembersByTag,
            Map<String, List<String>> entityMembersByTag,
            int edibleItemsCount,
            int toolItemsCount,
            int weaponItemsCount,
            int blockEntityBlocksCount,
            int creativeTabLinkedItems
    ) {
        public static Snapshot create(
                long buildTimestampMs,
                double buildDurationMs,
                List<ModEntry> mods,
                List<BlockEntry> blocks,
                List<ItemEntry> items,
                List<FluidEntry> fluids,
                List<EntityEntry> entities,
                List<MenuEntry> menus,
                List<TagEntry> allTags,
                Map<String, List<String>> blockMembersByTag,
                Map<String, List<String>> itemMembersByTag,
                Map<String, List<String>> fluidMembersByTag,
                Map<String, List<String>> entityMembersByTag,
                int creativeTabLinkedItems
        ) {
            Map<String, ModEntry> modsById = new HashMap<>(mods.size() * 2 + 1);
            for (ModEntry m : mods) modsById.put(m.modId(), m);

            Map<String, BlockEntry> blocksById = new HashMap<>(blocks.size() * 2 + 1);
            Map<String, List<BlockEntry>> blocksByMod = new HashMap<>();
            int beBlocks = 0;
            for (BlockEntry b : blocks) {
                blocksById.put(b.id(), b);
                blocksByMod.computeIfAbsent(b.namespace(), k -> new ArrayList<>()).add(b);
                if (b.hasBlockEntity()) beBlocks++;
            }

            Map<String, ItemEntry> itemsById = new HashMap<>(items.size() * 2 + 1);
            Map<String, List<ItemEntry>> itemsByMod = new HashMap<>();
            int edible = 0;
            int tools = 0;
            int weapons = 0;
            for (ItemEntry it : items) {
                itemsById.put(it.id(), it);
                itemsByMod.computeIfAbsent(it.namespace(), k -> new ArrayList<>()).add(it);
                if (it.edible()) edible++;
                if (it.isTool()) tools++;
                if (it.isWeapon()) weapons++;
            }

            Map<String, FluidEntry> fluidsById = new HashMap<>(fluids.size() * 2 + 1);
            Map<String, List<FluidEntry>> fluidsByMod = new HashMap<>();
            for (FluidEntry fl : fluids) {
                fluidsById.put(fl.id(), fl);
                fluidsByMod.computeIfAbsent(fl.namespace(), k -> new ArrayList<>()).add(fl);
            }

            Map<String, EntityEntry> entitiesById = new HashMap<>(entities.size() * 2 + 1);
            Map<String, List<EntityEntry>> entitiesByMod = new HashMap<>();
            for (EntityEntry en : entities) {
                entitiesById.put(en.id(), en);
                entitiesByMod.computeIfAbsent(en.namespace(), k -> new ArrayList<>()).add(en);
            }

            Map<String, MenuEntry> menusById = new HashMap<>(menus.size() * 2 + 1);
            Map<String, List<MenuEntry>> menusByMod = new HashMap<>();
            for (MenuEntry mn : menus) {
                menusById.put(mn.id(), mn);
                menusByMod.computeIfAbsent(mn.namespace(), k -> new ArrayList<>()).add(mn);
            }

            Map<String, List<TagEntry>> tagsById = new HashMap<>();
            Map<String, List<TagEntry>> tagsByMod = new HashMap<>();
            for (TagEntry tg : allTags) {
                tagsById.computeIfAbsent(tg.id(), k -> new ArrayList<>()).add(tg);
                tagsByMod.computeIfAbsent(tg.namespace(), k -> new ArrayList<>()).add(tg);
            }

            return new Snapshot(
                    buildTimestampMs,
                    buildDurationMs,
                    List.copyOf(mods),
                    Collections.unmodifiableMap(modsById),
                    List.copyOf(blocks),
                    Collections.unmodifiableMap(blocksById),
                    freezeLists(blocksByMod),
                    List.copyOf(items),
                    Collections.unmodifiableMap(itemsById),
                    freezeLists(itemsByMod),
                    List.copyOf(fluids),
                    Collections.unmodifiableMap(fluidsById),
                    freezeLists(fluidsByMod),
                    List.copyOf(entities),
                    Collections.unmodifiableMap(entitiesById),
                    freezeLists(entitiesByMod),
                    List.copyOf(menus),
                    Collections.unmodifiableMap(menusById),
                    freezeLists(menusByMod),
                    List.copyOf(allTags),
                    freezeLists(tagsById),
                    freezeLists(tagsByMod),
                    Collections.unmodifiableMap(new TreeMap<>(blockMembersByTag)),
                    Collections.unmodifiableMap(new TreeMap<>(itemMembersByTag)),
                    Collections.unmodifiableMap(new TreeMap<>(fluidMembersByTag)),
                    Collections.unmodifiableMap(new TreeMap<>(entityMembersByTag)),
                    edible,
                    tools,
                    weapons,
                    beBlocks,
                    creativeTabLinkedItems
            );
        }

        public int totalEntriesForMod(String modId) {
            return blocksByMod.getOrDefault(modId, List.of()).size()
                    + itemsByMod.getOrDefault(modId, List.of()).size()
                    + fluidsByMod.getOrDefault(modId, List.of()).size()
                    + entitiesByMod.getOrDefault(modId, List.of()).size()
                    + menusByMod.getOrDefault(modId, List.of()).size();
        }

        private static <T> Map<String, List<T>> freezeLists(Map<String, List<T>> map) {
            Map<String, List<T>> frozen = new HashMap<>(map.size() * 2 + 1);
            for (Map.Entry<String, List<T>> e : map.entrySet()) {
                frozen.put(e.getKey(), List.copyOf(e.getValue()));
            }
            return Collections.unmodifiableMap(frozen);
        }
    }
}
