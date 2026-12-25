package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Loads the bundled Minecraft + OalgoCraft 14-District Modpack Playbook
 * ({@code /assets/oalgomind/knowledge/playbook.json}) and exposes pure lookup,
 * topic listing, and weighted keyword search helpers plus RPC bindings:
 * <ul>
 *   <li>{@code knowledge.playbook} ({@code topic}, {@code query}, optional {@code limit})</li>
 *   <li>{@code knowledge.topics} (optional {@code category})</li>
 * </ul>
 * Zero hard dependencies on optional mods or live Minecraft client classes so unit tests
 * can exercise every method directly.
 */
public final class MinecraftPlaybook {
    public static final String RESOURCE_PATH = "/assets/oalgomind/knowledge/playbook.json";
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.playbook");

    private static volatile PlaybookData CACHED;
    private static final Object LOAD_LOCK = new Object();

    private MinecraftPlaybook() {
    }

    private record TopicEntry(
            String id,
            String category,
            String title,
            String district,
            int age,
            List<String> namespaces,
            List<String> aliases,
            JsonObject payload,
            String keyFieldsLower,
            String fullTextLower
    ) {
    }

    private record PlaybookData(
            JsonObject root,
            Map<String, TopicEntry> entries,
            Map<String, String> aliasToId,
            List<String> orderedIds
    ) {
    }

    /**
     * Registers {@code knowledge.playbook} and {@code knowledge.topics} on {@link MindContext#get()}.
     */
    public static void register() {
        register(MindContext.get());
    }

    /**
     * Registers {@code knowledge.playbook} and {@code knowledge.topics} on the given context.
     */
    public static void register(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("knowledge.playbook", params -> {
            String topic = JsonUtil.getString(params, "topic", "");
            String query = JsonUtil.getString(params, "query", "");
            int limit = JsonUtil.getInt(params, "limit", 10);
            return query(topic, query, limit);
        });
        ctx.registerRpc("knowledge.topics", params -> {
            String category = JsonUtil.getString(params, "category", "all");
            return listTopics(category);
        });
    }

    /**
     * Returns a deep copy of the parsed {@code playbook.json} root object.
     */
    public static JsonObject loadPlaybook() {
        return getData().root().deepCopy();
    }

    /**
     * Lists all playbook topics across all categories.
     */
    public static JsonObject listTopics() {
        return listTopics("all");
    }

    /**
     * Lists playbook topics filtered by {@code category}
     * ({@code all|vanilla|mods|addons|districts|tech|weapons|vehicles|pack|logistics|farming|space|computing|endgame|utility}).
     */
    public static JsonObject listTopics(String category) {
        PlaybookData data = getData();
        String cat = normalize(category);
        if (cat.isEmpty()) {
            cat = "all";
        }

        JsonArray vanillaTopics = new JsonArray();
        JsonArray modTopics = new JsonArray();
        JsonArray addonTopics = new JsonArray();
        JsonArray districtTopics = new JsonArray();
        JsonArray filtered = new JsonArray();

        for (String id : data.orderedIds()) {
            TopicEntry entry = data.entries().get(id);
            JsonObject summary = toSummary(entry);
            boolean isVanilla = id.startsWith("vanilla.");
            boolean isDistrict = id.startsWith("district.");
            boolean isAddon = id.startsWith("addon.");

            if (isVanilla) {
                vanillaTopics.add(summary);
            } else if (isDistrict) {
                districtTopics.add(summary);
            } else if (isAddon) {
                addonTopics.add(summary);
            } else {
                modTopics.add(summary);
            }

            if (matchesCategory(entry, id, cat)) {
                filtered.add(summary.deepCopy());
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("pack", JsonUtil.getString(data.root(), "pack", "OalgoCraft MC 26.4"));
        out.addProperty("category", cat);
        out.addProperty("total", filtered.size());
        out.add("topics", filtered);
        if ("all".equals(cat)) {
            out.add("vanilla", vanillaTopics);
            out.add("mods", modTopics);
            out.add("addons", addonTopics);
            out.add("districts", districtTopics);
            JsonObject aliasObj = new JsonObject();
            for (Map.Entry<String, String> e : data.aliasToId().entrySet()) {
                aliasObj.addProperty(e.getKey(), e.getValue());
            }
            out.add("aliases", aliasObj);
        }
        return out;
    }

    /**
     * Exact topic lookup supporting full keys ({@code vanilla.mining}, {@code mods.create}, {@code addon.createaddition},
     * {@code district.D7}), bare mod IDs ({@code oritech}, {@code create}), and aliases ({@code vs2}, {@code pnc}, {@code rs}, {@code ie}).
     */
    public static JsonObject lookupTopic(String topic) {
        PlaybookData data = getData();
        String norm = normalizeTopic(topic);
        if (norm.isEmpty()) {
            return overview(data);
        }

        if ("vanilla".equals(norm) && data.root().has("vanilla")) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("found", true);
            out.addProperty("topic", "vanilla");
            out.addProperty("category", "vanilla");
            out.add("entry", data.root().get("vanilla").deepCopy());
            return out;
        }
        if ("mods".equals(norm)) {
            return listTopics("mods");
        }
        if ("districts".equals(norm) && data.root().has("districts")) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("found", true);
            out.addProperty("topic", "districts");
            out.addProperty("category", "district");
            out.add("entry", data.root().get("districts").deepCopy());
            return out;
        }

        String resolvedId = resolveId(data, norm);
        if (resolvedId != null) {
            TopicEntry entry = data.entries().get(resolvedId);
            JsonObject out = JsonUtil.ok();
            out.addProperty("found", true);
            out.addProperty("topic", entry.id());
            out.addProperty("category", entry.category());
            out.addProperty("title", entry.title());
            if (!entry.district().isEmpty()) {
                out.addProperty("district", entry.district());
            }
            if (entry.age() > 0) {
                out.addProperty("age", entry.age());
            }
            out.add("entry", entry.payload().deepCopy());
            return out;
        }

        // Fall back to close suggestions via search
        JsonObject err = JsonUtil.err("NOT_FOUND", "Unknown playbook topic: " + topic);
        JsonObject searchHits = search(topic, 5);
        if (searchHits.has("results")) {
            err.add("suggestions", searchHits.get("results"));
        }
        return err;
    }

    /**
     * Weighted keyword search across all vanilla sections, mods, addons, and districts.
     */
    public static JsonObject search(String query, int limit) {
        PlaybookData data = getData();
        return searchScoped(data, query, null, limit);
    }

    /**
     * Unified handler for {@code knowledge.playbook}.
     */
    public static JsonObject query(String topic, String query, int limit) {
        PlaybookData data = getData();
        String normTopic = normalizeTopic(topic);
        String normQuery = query != null ? query.trim() : "";

        if (normTopic.isEmpty() && normQuery.isEmpty()) {
            return overview(data);
        }
        if (!normTopic.isEmpty() && normQuery.isEmpty()) {
            return lookupTopic(normTopic);
        }
        if (normTopic.isEmpty()) {
            return searchScoped(data, normQuery, null, limit);
        }

        String resolved = resolveId(data, normTopic);
        String scopePrefix = resolved != null ? resolved : normTopic;
        JsonObject scoped = searchScoped(data, normQuery, scopePrefix, limit);
        scoped.addProperty("scope", scopePrefix);
        if (resolved != null && data.entries().containsKey(resolved)) {
            scoped.add("entry", data.entries().get(resolved).payload().deepCopy());
        }
        return scoped;
    }

    private static JsonObject overview(PlaybookData data) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("pack", JsonUtil.getString(data.root(), "pack", "OalgoCraft MC 26.4"));
        out.addProperty("title", JsonUtil.getString(data.root(), "title", "OalgoCraft Playbook"));
        out.addProperty("description", JsonUtil.getString(data.root(), "description", ""));
        if (data.root().has("rpc_usage")) {
            out.add("usage", data.root().get("rpc_usage").deepCopy());
        }

        JsonArray vanillaKeys = new JsonArray();
        JsonArray modKeys = new JsonArray();
        JsonArray districtKeys = new JsonArray();
        int addonCount = 0;
        for (String id : data.orderedIds()) {
            if (id.startsWith("vanilla.")) {
                vanillaKeys.add(id.substring("vanilla.".length()));
            } else if (id.startsWith("district.")) {
                districtKeys.add(id.substring("district.".length()));
            } else if (id.startsWith("addon.")) {
                addonCount++;
            } else if (id.startsWith("mods.")) {
                modKeys.add(id.substring("mods.".length()));
            }
        }
        out.add("vanillaTopics", vanillaKeys);
        out.add("modTopics", modKeys);
        out.addProperty("addonTopicCount", addonCount);
        out.add("districts", districtKeys);
        out.addProperty("totalTopics", data.orderedIds().size());
        return out;
    }

    private static JsonObject searchScoped(PlaybookData data, String query, String scopePrefix, int limit) {
        int clamped = Math.max(1, Math.min(50, limit <= 0 ? 10 : limit));
        List<String> tokens = tokenize(query);
        if (tokens.isEmpty()) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("query", query != null ? query : "");
            out.addProperty("total", 0);
            out.add("results", new JsonArray());
            return out;
        }
        String phrase = String.join(" ", tokens);

        record ScoredHit(TopicEntry entry, int score) {
        }
        List<ScoredHit> hits = new ArrayList<>();

        for (String id : data.orderedIds()) {
            if (scopePrefix != null && !scopePrefix.isEmpty()) {
                boolean inScope = id.equals(scopePrefix)
                        || id.startsWith(scopePrefix + ".")
                        || (scopePrefix.startsWith("mods.")
                                && id.startsWith("addon.")
                                && scopePrefix.equals(data.entries().get(id).payload().has("_parent")
                                        ? data.entries().get(id).payload().get("_parent").getAsString()
                                        : ""));
                if (!inScope) {
                    continue;
                }
            }
            TopicEntry entry = data.entries().get(id);
            int score = scoreEntry(entry, phrase, tokens);
            if (score > 0) {
                hits.add(new ScoredHit(entry, score));
            }
        }

        hits.sort(Comparator.comparingInt(ScoredHit::score).reversed()
                .thenComparing(h -> h.entry().id()));

        JsonArray results = new JsonArray();
        int count = Math.min(clamped, hits.size());
        for (int i = 0; i < count; i++) {
            ScoredHit h = hits.get(i);
            JsonObject obj = toSummary(h.entry());
            obj.addProperty("score", h.score());
            obj.addProperty("snippet", buildSnippet(h.entry(), tokens));
            results.add(obj);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("query", query);
        out.addProperty("total", hits.size());
        out.add("results", results);
        return out;
    }

    private static int scoreEntry(TopicEntry entry, String phrase, List<String> tokens) {
        String idLower = entry.id().toLowerCase(Locale.ROOT);
        String shortId = idLower.contains(".") ? idLower.substring(idLower.lastIndexOf('.') + 1) : idLower;
        String titleLower = entry.title().toLowerCase(Locale.ROOT);

        int score = 0;
        if (idLower.equals(phrase) || shortId.equals(phrase)) {
            score += 60;
        }
        for (String alias : entry.aliases()) {
            if (alias.equals(phrase)) {
                score += 45;
            }
        }
        for (String ns : entry.namespaces()) {
            if (ns.equals(phrase)) {
                score += 45;
            }
        }
        if (titleLower.contains(phrase)) {
            score += 20;
        }

        // Consecutive phrase match in full text rewards exact technical idioms like "label gun" or "every 20 ticks"
        if (tokens.size() > 1 && entry.fullTextLower().contains(phrase)) {
            score += 30;
        }
        int bigramHits = 0;
        for (int i = 0; i < tokens.size() - 1; i++) {
            String bigram = tokens.get(i) + " " + tokens.get(i + 1);
            if (entry.fullTextLower().contains(bigram)) {
                bigramHits++;
            }
        }
        score += Math.min(bigramHits, 4) * 14;

        int matchedTokens = 0;
        for (String tok : tokens) {
            boolean hit = false;
            if (shortId.equals(tok)) {
                score += 40;
                hit = true;
            } else if (tok.length() >= 3 && idLower.contains(tok)) {
                score += 18;
                hit = true;
            }
            for (String alias : entry.aliases()) {
                if (alias.equals(tok)) {
                    score += 30;
                    hit = true;
                    break;
                }
            }
            for (String ns : entry.namespaces()) {
                if (ns.equals(tok)) {
                    score += 30;
                    hit = true;
                    break;
                } else if (tok.length() >= 4 && ns.contains(tok)) {
                    score += 10;
                    hit = true;
                }
            }
            if (titleLower.contains(tok)) {
                score += 12;
                hit = true;
            }
            if (entry.keyFieldsLower().contains(tok)) {
                score += 10;
                hit = true;
            }
            if (entry.fullTextLower().contains(tok)) {
                score += 4;
                hit = true;
            }
            if (hit) {
                matchedTokens++;
            }
        }

        score += matchedTokens * 10;
        if (matchedTokens == tokens.size() && tokens.size() > 1) {
            score += 25;
        }
        return score;
    }

    private static String buildSnippet(TopicEntry entry, List<String> tokens) {
        JsonObject p = entry.payload();
        String base = JsonUtil.getString(p, "summary", "");
        if (base.isEmpty()) {
            base = JsonUtil.getString(p, "notes", "");
        }
        if (base.isEmpty()) {
            base = entry.title();
        }
        String lower = base.toLowerCase(Locale.ROOT);
        for (String tok : tokens) {
            if (lower.contains(tok)) {
                return truncate(base, 240);
            }
        }

        // Otherwise pull a concise excerpt directly from matched text
        String full = p.toString();
        String fullLower = full.toLowerCase(Locale.ROOT);
        for (String tok : tokens) {
            int idx = fullLower.indexOf(tok);
            if (idx >= 0) {
                int start = Math.max(0, idx - 60);
                int end = Math.min(full.length(), idx + tok.length() + 140);
                String excerpt = full.substring(start, end).replaceAll("\\s+", " ").trim();
                return (start > 0 ? "..." : "") + excerpt + (end < full.length() ? "..." : "");
            }
        }
        return truncate(base, 240);
    }

    private static String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max - 3) + "...";
    }

    private static JsonObject toSummary(TopicEntry entry) {
        JsonObject o = new JsonObject();
        o.addProperty("id", entry.id());
        o.addProperty("category", entry.category());
        o.addProperty("title", entry.title());
        if (!entry.district().isEmpty()) {
            o.addProperty("district", entry.district());
        }
        if (entry.age() > 0) {
            o.addProperty("age", entry.age());
        }
        if (!entry.namespaces().isEmpty()) {
            JsonArray nsArr = new JsonArray();
            for (String ns : entry.namespaces()) {
                nsArr.add(ns);
            }
            o.add("namespaces", nsArr);
        }
        return o;
    }

    private static boolean matchesCategory(TopicEntry entry, String id, String cat) {
        if ("all".equals(cat)) {
            return true;
        }
        if ("vanilla".equals(cat)) {
            return id.startsWith("vanilla.");
        }
        if ("mods".equals(cat)) {
            return id.startsWith("mods.");
        }
        if ("addons".equals(cat)) {
            return id.startsWith("addon.");
        }
        if ("districts".equals(cat) || "district".equals(cat)) {
            return id.startsWith("district.");
        }
        return entry.category().equalsIgnoreCase(cat);
    }

    private static String resolveId(PlaybookData data, String normTopic) {
        if (data.entries().containsKey(normTopic)) {
            return normTopic;
        }
        if (data.entries().containsKey("mods." + normTopic)) {
            return "mods." + normTopic;
        }
        if (data.entries().containsKey("vanilla." + normTopic)) {
            return "vanilla." + normTopic;
        }
        if (data.entries().containsKey("addon." + normTopic)) {
            return "addon." + normTopic;
        }
        if (data.entries().containsKey("district." + normTopic.toUpperCase(Locale.ROOT))) {
            return "district." + normTopic.toUpperCase(Locale.ROOT);
        }
        if (data.aliasToId().containsKey(normTopic)) {
            return data.aliasToId().get(normTopic);
        }
        // Handle district case sensitivity inside dotted key (e.g., district.d1 -> district.D1)
        if (normTopic.startsWith("district.")) {
            String key = "district." + normTopic.substring("district.".length()).toUpperCase(Locale.ROOT);
            if (data.entries().containsKey(key)) {
                return key;
            }
        }
        // Handle dotted mod addon path like "create.addons.createaddition" or "create.createaddition"
        if (normTopic.contains(".")) {
            String tail = normTopic.substring(normTopic.lastIndexOf('.') + 1);
            if (data.entries().containsKey("addon." + tail)) {
                return "addon." + tail;
            }
            if (data.aliasToId().containsKey(tail)) {
                return data.aliasToId().get(tail);
            }
        }
        return null;
    }

    private static String normalizeTopic(String raw) {
        if (raw == null) {
            return "";
        }
        return raw.trim().toLowerCase(Locale.ROOT).replace(' ', '_').replace('-', '_');
    }

    private static String normalize(String raw) {
        return raw == null ? "" : raw.trim().toLowerCase(Locale.ROOT);
    }

    private static List<String> tokenize(String raw) {
        if (raw == null || raw.isBlank()) {
            return List.of();
        }
        String[] parts = raw.toLowerCase(Locale.ROOT).split("[^a-z0-9_:.]+");
        Set<String> seen = new LinkedHashSet<>();
        for (String p : parts) {
            String clean = p.trim();
            if (!clean.isEmpty()) {
                seen.add(clean);
            }
        }
        return List.copyOf(seen);
    }

    private static PlaybookData getData() {
        PlaybookData local = CACHED;
        if (local != null) {
            return local;
        }
        synchronized (LOAD_LOCK) {
            if (CACHED == null) {
                CACHED = loadInternal();
            }
            return CACHED;
        }
    }

    private static PlaybookData loadInternal() {
        try (InputStream is = MinecraftPlaybook.class.getResourceAsStream(RESOURCE_PATH)) {
            if (is == null) {
                LOG.error("[oalgomind] Missing playbook resource: {}", RESOURCE_PATH);
                return new PlaybookData(new JsonObject(), Map.of(), Map.of(), List.of());
            }
            try (InputStreamReader reader = new InputStreamReader(is, StandardCharsets.UTF_8)) {
                JsonElement parsed = JsonParser.parseReader(reader);
                if (!parsed.isJsonObject()) {
                    LOG.error("[oalgomind] Playbook root is not a JSON object");
                    return new PlaybookData(new JsonObject(), Map.of(), Map.of(), List.of());
                }
                return indexRoot(parsed.getAsJsonObject());
            }
        } catch (Exception e) {
            LOG.error("[oalgomind] Failed to load playbook resource {}", RESOURCE_PATH, e);
            return new PlaybookData(new JsonObject(), Map.of(), Map.of(), List.of());
        }
    }

    private static PlaybookData indexRoot(JsonObject root) {
        Map<String, TopicEntry> entries = new LinkedHashMap<>();
        Map<String, String> aliasToId = new LinkedHashMap<>();
        List<String> orderedIds = new ArrayList<>();

        // 1. Vanilla sections
        if (root.has("vanilla") && root.get("vanilla").isJsonObject()) {
            JsonObject vanilla = root.getAsJsonObject("vanilla");
            for (Map.Entry<String, JsonElement> e : vanilla.entrySet()) {
                if (!e.getValue().isJsonObject()) {
                    continue;
                }
                String id = "vanilla." + e.getKey().toLowerCase(Locale.ROOT);
                JsonObject obj = e.getValue().getAsJsonObject();
                addEntry(entries, aliasToId, orderedIds, id, "vanilla", obj, List.of(e.getKey().toLowerCase(Locale.ROOT)));
            }
        }

        // 2. Districts D1-D14
        if (root.has("districts") && root.get("districts").isJsonObject()) {
            JsonObject districts = root.getAsJsonObject("districts");
            for (Map.Entry<String, JsonElement> e : districts.entrySet()) {
                if (!e.getValue().isJsonObject()) {
                    continue;
                }
                String dKey = e.getKey();
                String id = "district." + dKey.toUpperCase(Locale.ROOT);
                JsonObject obj = e.getValue().getAsJsonObject();
                addEntry(entries, aliasToId, orderedIds, id, "district", obj,
                        List.of(dKey.toLowerCase(Locale.ROOT)));
            }
        }

        // 3. Mods & nested addons
        if (root.has("mods") && root.get("mods").isJsonObject()) {
            JsonObject mods = root.getAsJsonObject("mods");
            for (Map.Entry<String, JsonElement> e : mods.entrySet()) {
                if (!e.getValue().isJsonObject()) {
                    continue;
                }
                String modKey = e.getKey().toLowerCase(Locale.ROOT);
                String id = "mods." + modKey;
                JsonObject obj = e.getValue().getAsJsonObject();
                String cat = JsonUtil.getString(obj, "category", "mod");
                addEntry(entries, aliasToId, orderedIds, id, cat, obj, List.of(modKey));

                if (obj.has("addons") && obj.get("addons").isJsonObject()) {
                    JsonObject addons = obj.getAsJsonObject("addons");
                    for (Map.Entry<String, JsonElement> ae : addons.entrySet()) {
                        if (!ae.getValue().isJsonObject()) {
                            continue;
                        }
                        String addonKey = ae.getKey().toLowerCase(Locale.ROOT);
                        String addonId = "addon." + addonKey;
                        JsonObject addonObj = ae.getValue().getAsJsonObject().deepCopy();
                        addonObj.addProperty("_parent", id);
                        addEntry(entries, aliasToId, orderedIds, addonId, "addon", addonObj, List.of(addonKey));
                    }
                }
            }
        }

        // Explicit helpful shorthand aliases
        putAliasIfTargetExists(aliasToId, entries, "enchantment_industry", "addon.create_enchantment_industry");
        putAliasIfTargetExists(aliasToId, entries, "create_addons", "mods.create");
        putAliasIfTargetExists(aliasToId, entries, "mekanism_extras", "addon.mekanism_extras");
        putAliasIfTargetExists(aliasToId, entries, "mekanismgenerators", "addon.mekanismgenerators");
        putAliasIfTargetExists(aliasToId, entries, "compactmekanismmachinesplus", "addon.compactmekanismmachinesplus");
        putAliasIfTargetExists(aliasToId, entries, "extendedae", "addon.extendedae");
        putAliasIfTargetExists(aliasToId, entries, "advanced_ae", "addon.advanced_ae");
        putAliasIfTargetExists(aliasToId, entries, "megacells", "addon.megacells");
        putAliasIfTargetExists(aliasToId, entries, "immersivepetroleum", "addon.immersivepetroleum");
        putAliasIfTargetExists(aliasToId, entries, "immersivetech", "addon.immersivetech");
        putAliasIfTargetExists(aliasToId, entries, "valkyrienskies", "mods.vs2");
        putAliasIfTargetExists(aliasToId, entries, "vs_eureka", "mods.eureka");
        putAliasIfTargetExists(aliasToId, entries, "nether", "vanilla.nether_end");
        putAliasIfTargetExists(aliasToId, entries, "end", "vanilla.nether_end");
        putAliasIfTargetExists(aliasToId, entries, "food", "vanilla.food_hunger_healing");
        putAliasIfTargetExists(aliasToId, entries, "hunger", "vanilla.food_hunger_healing");
        putAliasIfTargetExists(aliasToId, entries, "survival", "vanilla.survival_priorities");

        return new PlaybookData(root, entries, aliasToId, List.copyOf(orderedIds));
    }

    private static void putAliasIfTargetExists(
            Map<String, String> aliasToId,
            Map<String, TopicEntry> entries,
            String alias,
            String targetId
    ) {
        if (entries.containsKey(targetId)) {
            aliasToId.putIfAbsent(alias.toLowerCase(Locale.ROOT), targetId);
        }
    }

    private static void addEntry(
            Map<String, TopicEntry> entries,
            Map<String, String> aliasToId,
            List<String> orderedIds,
            String id,
            String category,
            JsonObject payload,
            List<String> extraAliases
    ) {
        String title = JsonUtil.getString(payload, "title", id);
        String district = JsonUtil.getString(payload, "district", "");
        int age = JsonUtil.getInt(payload, "age", 0);

        List<String> namespaces = extractStringList(payload, "namespaces");
        if (namespaces.isEmpty()) {
            namespaces = extractStringList(payload, "mods");
        }
        Set<String> aliases = new LinkedHashSet<>(extraAliases);
        for (String a : extractStringList(payload, "aliases")) {
            aliases.add(normalizeTopic(a));
        }
        for (String ns : namespaces) {
            if (!id.startsWith("district.")) {
                aliasToId.putIfAbsent(ns.toLowerCase(Locale.ROOT), id);
            }
        }
        for (String a : aliases) {
            aliasToId.putIfAbsent(a, id);
        }

        StringBuilder keyFields = new StringBuilder();
        for (String field : List.of("key_blocks", "key_items", "multiblocks", "controls", "default_keybinds", "schematics", "nutrients")) {
            if (payload.has(field)) {
                keyFields.append(' ').append(payload.get(field).toString().toLowerCase(Locale.ROOT));
            }
        }

        TopicEntry entry = new TopicEntry(
                id,
                category,
                title,
                district,
                age,
                namespaces,
                List.copyOf(aliases),
                payload,
                keyFields.toString(),
                payload.toString().toLowerCase(Locale.ROOT)
        );
        entries.put(id, entry);
        orderedIds.add(id);
    }

    private static List<String> extractStringList(JsonObject obj, String key) {
        if (!obj.has(key) || !obj.get(key).isJsonArray()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : obj.getAsJsonArray(key)) {
            if (el != null && el.isJsonPrimitive()) {
                out.add(el.getAsString());
            }
        }
        return out;
    }
}
