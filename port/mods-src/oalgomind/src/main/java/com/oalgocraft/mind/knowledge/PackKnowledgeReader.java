package com.oalgocraft.mind.knowledge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Live OalgoCraft modpack progression and documentation reader backed by files under
 * {@code mc.gameDirectory} with zero compile-time dependencies on optional mods.
 *
 * <p>Provides lazy, thread-safe indexing and keyword search across:
 * <ul>
 *   <li>Ages progression ({@code config/oalgocraft/ages.json} and optional {@code age_unlock_quests.json})</li>
 *   <li>FTB Quests ({@code config/ftbquests/quests/**} and {@code quests/**}) via a lenient JSON5/SNBT parser</li>
 *   <li>Guidebooks ({@code patchouli_books/}, {@code documentation/**.md}, and mod JAR
 *       Patchouli / GuideME / Modonomicon entries)</li>
 *   <li>KubeJS scripts ({@code kubejs/**.js}) and recipe override search</li>
 * </ul>
 */
public final class PackKnowledgeReader {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.knowledge.pack");

    private static final int MAX_JSON_DEPTH = 64;
    private static final int MAX_TEXT_FILE_BYTES = 2 * 1024 * 1024;
    private static final int MAX_GUIDE_TEXT_CHARS = 65_536;
    private static final int MAX_GUIDE_DOCS = 20_000;
    private static final int DEFAULT_QUEST_LIMIT = 20;
    private static final int MAX_QUEST_LIMIT = 200;
    private static final int DEFAULT_GUIDE_LIMIT = 15;
    private static final int MAX_GUIDE_LIMIT = 100;
    private static final int DEFAULT_KUBEJS_LIMIT = 30;
    private static final int MAX_KUBEJS_LIMIT = 200;
    private static final int DEFAULT_EXCERPT_CHARS = 240;
    private static final int MAX_EXCERPT_CHARS = 800;
    private static final int DEFAULT_AGE_DETAIL_LIMIT = 50;

    private static final Pattern PATCHOULI_FORMAT = Pattern.compile("\\$\\([^)]*\\)");
    private static final Pattern MODONOMICON_COLOR = Pattern.compile("\\[#\\]\\([^)]*\\)");
    private static final Pattern MARKDOWN_LINK = Pattern.compile("\\[([^\\]]+)\\]\\([^)]*\\)");
    private static final Pattern MULTI_SPACE = Pattern.compile("\\s+");
    private static final Pattern AGE_TAG_PATTERN = Pattern.compile("^age_(\\d+)$", Pattern.CASE_INSENSITIVE);
    private static final Pattern WHITESPACE_SPLIT = Pattern.compile("\\s+");

    private static final Pattern PATCHOULI_JAR_PATH =
            Pattern.compile("^assets/([^/]+)/patchouli_books/([^/]+)/(.+)\\.json$");
    private static final Pattern GUIDEME_JAR_PATH =
            Pattern.compile("^assets/([^/]+)/guideme_guides/([^/]+)/(.+)\\.md$");
    private static final Pattern MODONOMICON_JAR_PATH =
            Pattern.compile("^(?:assets|data)/([^/]+)/modonomicon/(?:books/([^/]+)/)?(.+)\\.json$");
    private static final Pattern LOCALE_PATH_PATTERN = Pattern.compile("/([a-z]{2}_[a-z]{2})/");

    private static final List<RecipeActionRule> RECIPE_ACTION_RULES = List.of(
            new RecipeActionRule("remove", Pattern.compile("\\.remove\\s*\\(")),
            new RecipeActionRule("replaceInput", Pattern.compile("\\.replaceInput\\s*\\(")),
            new RecipeActionRule("replaceOutput", Pattern.compile("\\.replaceOutput\\s*\\(")),
            new RecipeActionRule("shaped", Pattern.compile("\\.shaped\\s*\\(")),
            new RecipeActionRule("shapeless", Pattern.compile("\\.shapeless\\s*\\(")),
            new RecipeActionRule("smelting", Pattern.compile("\\.(?:smelting|blasting|smoking|campfireCooking)\\s*\\(")),
            new RecipeActionRule("stonecutting", Pattern.compile("\\.stonecutting\\s*\\(")),
            new RecipeActionRule("smithing", Pattern.compile("\\.smithing\\s*\\(")),
            new RecipeActionRule("custom", Pattern.compile("\\.custom\\s*\\(")),
            new RecipeActionRule("modify", Pattern.compile("\\.(?:forEachRecipe|modify)\\s*\\(")),
            new RecipeActionRule("tags", Pattern.compile("ServerEvents\\.tags|\\.add\\s*\\(|\\.removeAll\\s*\\(")),
            new RecipeActionRule("register", Pattern.compile("StartupEvents\\.registry|\\.create\\s*\\(")),
            new RecipeActionRule("jei", Pattern.compile("JEI|jei|hideItems|addItems", Pattern.CASE_INSENSITIVE))
    );

    private static final Set<String> RECIPE_SCOPES = Set.of("server_scripts", "startup_scripts");

    private static final List<String> RPC_METHODS = List.of(
            "knowledge.ages",
            "knowledge.quests",
            "knowledge.guides",
            "knowledge.kubejs",
            "knowledge.pack_summary"
    );

    private final MindContext context;
    private final Path explicitGameDir;

    private final Object agesLock = new Object();
    private volatile AgesSnapshot cachedAges;
    private volatile long cachedAgesMtime = Long.MIN_VALUE;
    private volatile long cachedUnlockMtime = Long.MIN_VALUE;

    private final Object questsLock = new Object();
    private volatile QuestsSnapshot cachedQuests;

    private final Object guidesLock = new Object();
    private volatile GuidesSnapshot cachedGuides;

    private final Object kubejsLock = new Object();
    private volatile KubeJsSnapshot cachedKubeJs;

    public PackKnowledgeReader() {
        this(MindContext.get(), null, true);
    }

    public PackKnowledgeReader(Path gameDir) {
        this(MindContext.get(), gameDir, false);
    }

    public PackKnowledgeReader(MindContext context, Path gameDir, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        this.explicitGameDir = gameDir;
        if (registerInContext) {
            register();
        }
    }

    public static PackKnowledgeReader install() {
        return install(MindContext.get());
    }

    public static PackKnowledgeReader install(MindContext context) {
        return context.findService(PackKnowledgeReader.class)
                .orElseGet(() -> new PackKnowledgeReader(context, null, true));
    }

    public void register() {
        context.registerService(PackKnowledgeReader.class, this);
        context.registerRpc("knowledge.ages", this::handleAges);
        context.registerRpc("knowledge.quests", this::handleQuests);
        context.registerRpc("knowledge.guides", this::handleGuides);
        context.registerRpc("knowledge.kubejs", this::handleKubeJs);
        context.registerRpc("knowledge.pack_summary", this::handlePackSummary);
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    public JsonObject handleAges(JsonObject params) {
        boolean reload = JsonUtil.getBool(params, "reload", false);
        AgesSnapshot ages = getAges(reload);
        JsonObject out = JsonUtil.ok();
        out.addProperty("present", ages.present());
        out.addProperty("sourcePath", ages.sourcePath());
        if (!ages.present()) {
            out.addProperty("message", "config/oalgocraft/ages.json not found");
            out.add("ages", new JsonArray());
            return out;
        }

        out.addProperty("version", ages.version());
        out.addProperty("ageCount", ages.ages().size());
        out.addProperty("fallbackAge", ages.fallbackAge());
        out.addProperty("exemptCreative", ages.exemptCreative());
        out.add("exemptItems", toJsonStringArray(ages.exemptItems()));

        String itemQuery = trimToNull(JsonUtil.getString(params, "item", null));
        String modQuery = trimToNull(JsonUtil.getString(params, "modId",
                JsonUtil.getString(params, "mod", null)));
        String dimQuery = trimToNull(JsonUtil.getString(params, "dimension", null));
        String structQuery = trimToNull(JsonUtil.getString(params, "structure", null));
        String ageFilter = trimToNull(JsonUtil.getString(params, "age", null));
        String keyword = trimToNull(JsonUtil.getString(params, "query", null));
        boolean includeDetails = JsonUtil.getBool(params, "includeDetails", false);
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_AGE_DETAIL_LIMIT), 1, 500);

        if (itemQuery != null) {
            out.add("resolvedItem", resolveItemAge(ages, itemQuery).toJson());
        }
        if (modQuery != null) {
            out.add("resolvedMod", resolveNamespaceAge(ages, modQuery).toJson());
        }
        if (dimQuery != null) {
            out.add("resolvedDimension", resolveDimensionAge(ages, dimQuery).toJson());
        }
        if (structQuery != null) {
            out.add("resolvedStructure", resolveStructureAge(ages, structQuery).toJson());
        }

        if (keyword != null) {
            out.addProperty("query", keyword);
            out.add("matches", searchAges(ages, keyword, limit));
        }

        JsonArray agesArr = new JsonArray();
        boolean singleAgeRequested = ageFilter != null;
        for (AgeDef def : ages.ages()) {
            if (singleAgeRequested && !matchesAgeFilter(def, ageFilter)) {
                continue;
            }
            agesArr.add(serializeAge(def, ages, singleAgeRequested || includeDetails, limit));
        }
        out.add("ages", agesArr);

        JsonObject counts = new JsonObject();
        counts.addProperty("namespaces", ages.namespaces().size());
        counts.addProperty("items", ages.items().size());
        counts.addProperty("patterns", ages.patterns().size());
        counts.addProperty("tags", ages.tags().size());
        counts.addProperty("dimensions", ages.dimensions().size());
        counts.addProperty("structureIds", ages.structureIds().size());
        counts.addProperty("structurePatterns", ages.structurePatterns().size());
        counts.addProperty("structureNamespaces", ages.structureNamespaces().size());
        counts.addProperty("unlockQuests", ages.unlockQuestsByAge().size());
        out.add("ruleCounts", counts);

        JsonObject structuresObj = new JsonObject();
        structuresObj.addProperty("enabled", ages.structuresEnabled());
        structuresObj.addProperty("blockLocate", ages.structuresBlockLocate());
        structuresObj.addProperty("blockEntry", ages.structuresBlockEntry());
        structuresObj.addProperty("blockInteraction", ages.structuresBlockInteraction());
        structuresObj.addProperty("fallbackAge", ages.structureFallbackAge());
        out.add("structures", structuresObj);
        return out;
    }

    public JsonObject handleQuests(JsonObject params) {
        boolean reload = JsonUtil.getBool(params, "reload", false);
        QuestsSnapshot snapshot = getQuests(reload);

        String query = trimToNull(JsonUtil.getString(params, "query", null));
        String chapterFilter = trimToNull(JsonUtil.getString(params, "chapter", null));
        String sourceFilter = normalizeLower(JsonUtil.getString(params, "source", "all"));
        int ageFilter = params != null && params.has("age") && !params.get("age").isJsonNull()
                ? JsonUtil.getInt(params, "age", -1)
                : -1;
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_QUEST_LIMIT), 1, MAX_QUEST_LIMIT);

        String[] terms = tokenize(query);
        String chapterLower = chapterFilter != null ? chapterFilter.toLowerCase(Locale.ROOT) : null;

        List<ScoredQuest> scored = new ArrayList<>();
        for (QuestEntry quest : snapshot.quests()) {
            if (!"all".equals(sourceFilter) && !sourceFilter.isEmpty()
                    && !quest.source().equalsIgnoreCase(sourceFilter)) {
                continue;
            }
            if (ageFilter > 0 && quest.age() != ageFilter) {
                continue;
            }
            if (chapterLower != null && !matchesChapter(quest, chapterLower)) {
                continue;
            }
            int score = terms.length == 0 ? sourceRankBoost(quest.source()) : scoreQuest(quest, query, terms);
            if (score > 0) {
                scored.add(new ScoredQuest(quest, score));
            }
        }

        scored.sort(Comparator.comparingInt(ScoredQuest::score).reversed()
                .thenComparingInt(s -> s.quest().age() > 0 ? s.quest().age() : 999)
                .thenComparing(s -> s.quest().chapterTitle())
                .thenComparing(s -> s.quest().title()));

        JsonArray results = new JsonArray();
        int returned = Math.min(limit, scored.size());
        for (int i = 0; i < returned; i++) {
            ScoredQuest sq = scored.get(i);
            JsonObject obj = sq.quest().toJson();
            if (terms.length > 0) {
                obj.addProperty("score", sq.score());
            }
            results.add(obj);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("present", !snapshot.rootsFound().isEmpty());
        out.add("roots", toJsonStringArray(snapshot.rootsFound()));
        out.addProperty("chapterCount", snapshot.chapters().size());
        out.addProperty("totalQuests", snapshot.quests().size());
        out.addProperty("langKeysLoaded", snapshot.langKeyCount());
        out.addProperty("parseErrors", snapshot.parseErrors());
        out.addProperty("matched", scored.size());
        out.addProperty("count", results.size());
        out.add("results", results);

        if (query == null && chapterFilter == null) {
            JsonArray chapterSummaries = new JsonArray();
            for (ChapterInfo ch : snapshot.chapters()) {
                chapterSummaries.add(ch.toJson());
            }
            out.add("chapters", chapterSummaries);
        }
        return out;
    }

    public JsonObject handleGuides(JsonObject params) {
        boolean reload = JsonUtil.getBool(params, "reload", false);
        GuidesSnapshot snapshot = getGuides(reload);

        String query = trimToNull(JsonUtil.getString(params, "query", null));
        String modFilter = normalizeLower(JsonUtil.getString(params, "modId",
                JsonUtil.getString(params, "mod", null)));
        String formatFilter = normalizeLower(JsonUtil.getString(params, "format", null));
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_GUIDE_LIMIT), 1, MAX_GUIDE_LIMIT);
        int excerptChars = clamp(JsonUtil.getInt(params, "excerptChars", DEFAULT_EXCERPT_CHARS), 60, MAX_EXCERPT_CHARS);

        String[] terms = tokenize(query);
        List<ScoredGuide> scored = new ArrayList<>();
        for (GuideDoc doc : snapshot.docs()) {
            if (!modFilter.isEmpty() && !doc.modId().toLowerCase(Locale.ROOT).equals(modFilter)
                    && !doc.modId().toLowerCase(Locale.ROOT).contains(modFilter)) {
                continue;
            }
            if (!formatFilter.isEmpty() && !doc.format().equalsIgnoreCase(formatFilter)) {
                continue;
            }
            int score = terms.length == 0 ? 10 : scoreGuide(doc, query, terms);
            if (score > 0) {
                scored.add(new ScoredGuide(doc, score));
            }
        }

        scored.sort(Comparator.comparingInt(ScoredGuide::score).reversed()
                .thenComparing(s -> s.doc().modId())
                .thenComparing(s -> s.doc().title()));

        JsonArray results = new JsonArray();
        int returned = Math.min(limit, scored.size());
        for (int i = 0; i < returned; i++) {
            ScoredGuide sg = scored.get(i);
            GuideDoc doc = sg.doc();
            JsonObject obj = new JsonObject();
            obj.addProperty("title", doc.title());
            obj.addProperty("modId", doc.modId());
            obj.addProperty("book", doc.book());
            obj.addProperty("format", doc.format());
            obj.addProperty("locale", doc.locale());
            obj.addProperty("source", doc.source());
            obj.addProperty("path", doc.path());
            obj.addProperty("excerpt", buildExcerpt(doc.text(), terms, excerptChars));
            if (terms.length > 0) {
                obj.addProperty("score", sg.score());
            }
            results.add(obj);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("indexed", true);
        out.addProperty("totalDocs", snapshot.docs().size());
        out.addProperty("jarsScanned", snapshot.jarsScanned());
        out.addProperty("jarsWithGuides", snapshot.jarsWithGuides());
        out.addProperty("truncated", snapshot.truncated());
        out.add("sourceCounts", mapToJsonCounts(snapshot.sourceCounts()));
        out.add("formatCounts", mapToJsonCounts(snapshot.formatCounts()));
        out.addProperty("matched", scored.size());
        out.addProperty("count", results.size());
        out.add("results", results);
        return out;
    }

    public JsonObject handleKubeJs(JsonObject params) {
        boolean reload = JsonUtil.getBool(params, "reload", false);
        KubeJsSnapshot snapshot = getKubeJs(reload);

        String query = trimToNull(JsonUtil.getString(params, "query", null));
        String scopeParam = normalizeLower(JsonUtil.getString(params, "scope", null));
        boolean recipesOnly = JsonUtil.getBool(params, "recipesOnly", false);
        int limit = clamp(JsonUtil.getInt(params, "limit", DEFAULT_KUBEJS_LIMIT), 1, MAX_KUBEJS_LIMIT);

        JsonArray scriptsArr = new JsonArray();
        for (KubeJsScript script : snapshot.scripts()) {
            if (!scopeMatches(script.scope(), scopeParam)) {
                continue;
            }
            scriptsArr.add(script.toSummaryJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("present", snapshot.present());
        out.addProperty("scriptCount", snapshot.scripts().size());
        out.add("scopeCounts", mapToJsonCounts(snapshot.scopeCounts()));
        out.add("scripts", scriptsArr);

        if (query != null || recipesOnly) {
            String effectiveScope = scopeParam.isEmpty() ? "recipes" : scopeParam;
            String[] terms = tokenize(query);
            JsonArray matches = new JsonArray();
            int totalMatches = 0;

            for (KubeJsScript script : snapshot.scripts()) {
                if (!scopeMatches(script.scope(), effectiveScope)) {
                    continue;
                }
                List<String> lines = script.lines();
                for (int i = 0; i < lines.size(); i++) {
                    String line = lines.get(i);
                    String action = detectRecipeAction(line);
                    if (recipesOnly && action == null) {
                        continue;
                    }
                    if (terms.length > 0) {
                        String lower = line.toLowerCase(Locale.ROOT);
                        if (!containsAllTerms(lower, terms)) {
                            continue;
                        }
                    } else if (action == null) {
                        continue;
                    }
                    totalMatches++;
                    if (matches.size() < limit) {
                        JsonObject m = new JsonObject();
                        m.addProperty("path", script.relativePath());
                        m.addProperty("scope", script.scope());
                        m.addProperty("line", i + 1);
                        m.addProperty("action", action != null ? action : "match");
                        m.addProperty("snippet", truncate(line.trim(), 220));
                        matches.add(m);
                    }
                }
            }

            if (query != null) {
                out.addProperty("query", query);
            }
            out.addProperty("searchScope", effectiveScope);
            out.addProperty("matchCount", totalMatches);
            out.addProperty("count", matches.size());
            out.add("matches", matches);
        }
        return out;
    }

    public JsonObject handlePackSummary(JsonObject params) {
        boolean reload = JsonUtil.getBool(params, "reload", false);
        boolean includeGuides = JsonUtil.getBool(params, "includeGuides", false);
        Path gameDir = resolveGameDir();

        AgesSnapshot ages = getAges(reload);
        QuestsSnapshot quests = getQuests(reload);
        KubeJsSnapshot kubejs = getKubeJs(reload);
        GuidesSnapshot guides = (includeGuides || reload) ? getGuides(reload) : cachedGuides;

        JsonObject out = JsonUtil.ok();
        out.addProperty("gameDirectory", gameDir.toString());

        JsonObject agesObj = new JsonObject();
        agesObj.addProperty("present", ages.present());
        agesObj.addProperty("version", ages.version());
        agesObj.addProperty("ageCount", ages.ages().size());
        agesObj.addProperty("fallbackAge", ages.fallbackAge());
        agesObj.addProperty("exemptItemCount", ages.exemptItems().size());
        agesObj.addProperty("namespaceCount", ages.namespaces().size());
        agesObj.addProperty("itemCount", ages.items().size());
        agesObj.addProperty("patternCount", ages.patterns().size());
        agesObj.addProperty("tagCount", ages.tags().size());
        agesObj.addProperty("dimensionCount", ages.dimensions().size());
        agesObj.addProperty("structureCount",
                ages.structureIds().size() + ages.structurePatterns().size() + ages.structureNamespaces().size());
        agesObj.addProperty("unlockQuestCount", ages.unlockQuestsByAge().size());
        JsonArray names = new JsonArray();
        for (AgeDef def : ages.ages()) {
            names.add(def.id() + ":" + def.name());
        }
        agesObj.add("ageNames", names);
        out.add("ages", agesObj);

        int ftbCount = 0;
        int contentCount = 0;
        int codexCount = 0;
        for (QuestEntry q : quests.quests()) {
            switch (q.source()) {
                case "ftbquests" -> ftbCount++;
                case "oalgocraft_content" -> contentCount++;
                case "oalgocraft_codex" -> codexCount++;
                default -> { }
            }
        }
        JsonObject questsObj = new JsonObject();
        questsObj.addProperty("present", !quests.rootsFound().isEmpty());
        questsObj.add("roots", toJsonStringArray(quests.rootsFound()));
        questsObj.addProperty("chapterCount", quests.chapters().size());
        questsObj.addProperty("totalQuests", quests.quests().size());
        questsObj.addProperty("ftbQuests", ftbCount);
        questsObj.addProperty("contentQuests", contentCount);
        questsObj.addProperty("codexQuests", codexCount);
        questsObj.addProperty("langKeysLoaded", quests.langKeyCount());
        out.add("quests", questsObj);

        JsonObject guidesObj = new JsonObject();
        Path patchouliDir = gameDir.resolve("patchouli_books");
        Path docDir = gameDir.resolve("documentation");
        guidesObj.addProperty("patchouliDirPresent", Files.isDirectory(patchouliDir));
        guidesObj.addProperty("documentationDirPresent", Files.isDirectory(docDir));
        guidesObj.addProperty("documentationFileCount", countFilesWithExtension(docDir, ".md"));
        guidesObj.addProperty("indexed", guides != null);
        if (guides != null) {
            guidesObj.addProperty("cachedDocCount", guides.docs().size());
            guidesObj.addProperty("jarsScanned", guides.jarsScanned());
            guidesObj.addProperty("jarsWithGuides", guides.jarsWithGuides());
            guidesObj.add("sourceCounts", mapToJsonCounts(guides.sourceCounts()));
            guidesObj.add("formatCounts", mapToJsonCounts(guides.formatCounts()));
        }
        out.add("guides", guidesObj);

        int recipeScripts = 0;
        for (KubeJsScript s : kubejs.scripts()) {
            if (RECIPE_SCOPES.contains(s.scope()) && !s.actions().isEmpty()) {
                recipeScripts++;
            }
        }
        JsonObject kjsObj = new JsonObject();
        kjsObj.addProperty("present", kubejs.present());
        kjsObj.addProperty("scriptCount", kubejs.scripts().size());
        kjsObj.addProperty("recipeScriptCount", recipeScripts);
        kjsObj.add("scopeCounts", mapToJsonCounts(kubejs.scopeCounts()));
        out.add("kubejs", kjsObj);

        out.add("rpcMethods", toJsonStringArray(RPC_METHODS));
        return out;
    }

    // -------------------------------------------------------------------------
    // Public reusable helpers (also unit-testable without booting MC)
    // -------------------------------------------------------------------------

    /**
     * Parses lenient JSON5 or SNBT text into a Gson {@link JsonElement}.
     * Supports comments ({@code //} and {@code /* *\/}), unquoted keys, single-quoted strings,
     * trailing commas, SNBT omitted commas, typed arrays ({@code [I; 1, 2]}), and numeric suffixes
     * ({@code L}, {@code d}, {@code f}, {@code b}, {@code s}).
     */
    public static JsonElement parseJson5OrSnbt(String raw) {
        if (raw == null || raw.isBlank()) {
            return JsonNull.INSTANCE;
        }
        return new LenientParser(raw).parseValue();
    }

    public AgeResolution resolveItemAge(String itemId) {
        return resolveItemAge(getAges(false), itemId);
    }

    public AgeResolution resolveDimensionAge(String dimensionId) {
        return resolveDimensionAge(getAges(false), dimensionId);
    }

    public AgeResolution resolveStructureAge(String structureId) {
        return resolveStructureAge(getAges(false), structureId);
    }

    public void invalidateCaches() {
        cachedAges = null;
        cachedAgesMtime = Long.MIN_VALUE;
        cachedUnlockMtime = Long.MIN_VALUE;
        cachedQuests = null;
        cachedGuides = null;
        cachedKubeJs = null;
    }

    // -------------------------------------------------------------------------
    // Ages Progression Loading & Resolution
    // -------------------------------------------------------------------------

    private AgesSnapshot getAges(boolean reload) {
        Path gameDir = resolveGameDir();
        Path agesPath = gameDir.resolve("config").resolve("oalgocraft").resolve("ages.json");
        Path unlockPath = gameDir.resolve("config").resolve("oalgocraft").resolve("age_unlock_quests.json");
        long agesMtime = safeMtime(agesPath);
        long unlockMtime = safeMtime(unlockPath);

        AgesSnapshot snap = cachedAges;
        if (!reload && snap != null && agesMtime == cachedAgesMtime && unlockMtime == cachedUnlockMtime) {
            return snap;
        }
        synchronized (agesLock) {
            agesMtime = safeMtime(agesPath);
            unlockMtime = safeMtime(unlockPath);
            snap = cachedAges;
            if (!reload && snap != null && agesMtime == cachedAgesMtime && unlockMtime == cachedUnlockMtime) {
                return snap;
            }
            snap = loadAges(agesPath, unlockPath);
            cachedAges = snap;
            cachedAgesMtime = agesMtime;
            cachedUnlockMtime = unlockMtime;
            return snap;
        }
    }

    private static AgesSnapshot loadAges(Path agesPath, Path unlockPath) {
        if (!Files.isRegularFile(agesPath)) {
            return AgesSnapshot.empty(agesPath.toString());
        }
        try {
            String raw = readUtf8Bounded(agesPath, MAX_TEXT_FILE_BYTES);
            JsonElement parsed = parseJson5OrSnbt(raw);
            if (!(parsed instanceof JsonObject root)) {
                return AgesSnapshot.empty(agesPath.toString());
            }

            int version = JsonUtil.getInt(root, "version", 1);
            int fallbackAge = JsonUtil.getInt(root, "fallback_age", 1);
            boolean exemptCreative = JsonUtil.getBool(root, "exempt_creative", true);

            Set<String> exemptItems = new LinkedHashSet<>();
            addStringArray(root.get("exempt_items"), exemptItems);
            Set<String> exemptIds = new LinkedHashSet<>();
            List<String> exemptGlobs = new ArrayList<>();
            for (String rawExempt : exemptItems) {
                String normExempt = normalizeGlob(rawExempt);
                if (normExempt.isEmpty()) {
                    continue;
                }
                if (hasWildcard(normExempt)) {
                    exemptGlobs.add(normExempt);
                } else {
                    exemptIds.add(normExempt);
                }
            }

            Map<Integer, String> unlockQuests = new TreeMap<>();
            if (Files.isRegularFile(unlockPath)) {
                try {
                    JsonElement unlockEl = parseJson5OrSnbt(readUtf8Bounded(unlockPath, MAX_TEXT_FILE_BYTES));
                    if (unlockEl instanceof JsonObject unlockObj) {
                        for (Map.Entry<String, JsonElement> e : unlockObj.entrySet()) {
                            Integer id = parseIntSafe(e.getKey());
                            String qid = asString(e.getValue());
                            if (id != null && qid != null) {
                                unlockQuests.put(id, qid);
                            }
                        }
                    }
                } catch (Exception ex) {
                    LOG.warn("Failed reading age_unlock_quests.json: {}", ex.getMessage());
                }
            }

            Map<String, Integer> namespaces = readIntMap(root.get("namespaces"));
            Map<String, Integer> items = readIntMap(root.get("items"));
            PatternIndex patternIndex = readPatternIndex(root.get("patterns"));
            List<PatternRule> patterns = patternIndex.allRules();
            Map<String, Integer> tags = readIntMap(root.get("tags"));
            Map<String, Integer> dimensions = readIntMap(root.get("dimensions"));

            boolean structEnabled = false;
            boolean structBlockLocate = false;
            boolean structBlockEntry = false;
            boolean structBlockInteraction = false;
            int structFallbackAge = fallbackAge;
            Map<String, Integer> structIds = Map.of();
            PatternIndex structPatternIndex = PatternIndex.EMPTY;
            List<PatternRule> structPatterns = List.of();
            Map<String, Integer> structTags = Map.of();
            Map<String, Integer> structNamespaces = Map.of();

            if (root.has("structures") && root.get("structures").isJsonObject()) {
                JsonObject s = root.getAsJsonObject("structures");
                structEnabled = JsonUtil.getBool(s, "enabled", true);
                structBlockLocate = JsonUtil.getBool(s, "block_locate", false);
                structBlockEntry = JsonUtil.getBool(s, "block_entry", false);
                structBlockInteraction = JsonUtil.getBool(s, "block_interaction", false);
                structFallbackAge = JsonUtil.getInt(s, "fallback_age", fallbackAge);
                structIds = readIntMap(s.get("ids"));
                structPatternIndex = readPatternIndex(s.get("patterns"));
                structPatterns = structPatternIndex.allRules();
                structTags = readIntMap(s.get("tags"));
                structNamespaces = readIntMap(s.get("namespaces"));
            }

            Map<Integer, List<String>> modsByAge = new HashMap<>();
            Map<Integer, List<String>> itemsByAge = new HashMap<>();
            Map<Integer, List<String>> dimsByAge = new HashMap<>();
            Map<Integer, List<String>> tagsByAge = new HashMap<>();
            Map<Integer, List<String>> patternsByAge = new HashMap<>();
            Map<Integer, List<String>> structIdsByAge = new HashMap<>();
            Map<Integer, List<String>> structModsByAge = new HashMap<>();
            Map<Integer, List<String>> structPatternsByAge = new HashMap<>();

            namespaces.forEach((k, v) -> modsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            items.forEach((k, v) -> itemsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            dimensions.forEach((k, v) -> dimsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            tags.forEach((k, v) -> tagsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            for (PatternRule pr : patterns) {
                patternsByAge.computeIfAbsent(pr.age(), ignored -> new ArrayList<>()).add(pr.pattern());
            }
            structIds.forEach((k, v) -> structIdsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            structNamespaces.forEach((k, v) -> structModsByAge.computeIfAbsent(v, ignored -> new ArrayList<>()).add(k));
            for (PatternRule pr : structPatterns) {
                structPatternsByAge.computeIfAbsent(pr.age(), ignored -> new ArrayList<>()).add(pr.pattern());
            }

            List<AgeDef> ageDefs = new ArrayList<>();
            Map<Integer, AgeDef> byId = new LinkedHashMap<>();
            if (root.has("ages") && root.get("ages").isJsonArray()) {
                for (JsonElement el : root.getAsJsonArray("ages")) {
                    if (!(el instanceof JsonObject obj)) {
                        continue;
                    }
                    int id = JsonUtil.getInt(obj, "id", -1);
                    if (id < 0) {
                        continue;
                    }
                    String key = JsonUtil.getString(obj, "key", "age_" + id);
                    String name = JsonUtil.getString(obj, "name", key);
                    String color = JsonUtil.getString(obj, "color", "#FFFFFF");
                    AgeDef def = new AgeDef(
                            id,
                            key,
                            name,
                            color,
                            unlockQuests.get(id),
                            sortedCopy(modsByAge.get(id)),
                            sortedCopy(itemsByAge.get(id)),
                            sortedCopy(dimsByAge.get(id)),
                            sortedCopy(tagsByAge.get(id)),
                            immutableCopy(patternsByAge.get(id)),
                            sortedCopy(structIdsByAge.get(id)),
                            sortedCopy(structModsByAge.get(id)),
                            immutableCopy(structPatternsByAge.get(id))
                    );
                    ageDefs.add(def);
                    byId.put(id, def);
                }
            }
            ageDefs.sort(Comparator.comparingInt(AgeDef::id));

            return new AgesSnapshot(
                    true,
                    agesPath.toString(),
                    version,
                    fallbackAge,
                    exemptCreative,
                    List.copyOf(exemptItems),
                    Set.copyOf(exemptIds),
                    List.copyOf(exemptGlobs),
                    List.copyOf(ageDefs),
                    Collections.unmodifiableMap(byId),
                    Collections.unmodifiableMap(unlockQuests),
                    namespaces,
                    items,
                    patterns,
                    patternIndex,
                    tags,
                    dimensions,
                    structEnabled,
                    structBlockLocate,
                    structBlockEntry,
                    structBlockInteraction,
                    structFallbackAge,
                    structIds,
                    structPatterns,
                    structPatternIndex,
                    structTags,
                    structNamespaces
            );
        } catch (Exception ex) {
            LOG.warn("Failed parsing ages.json at {}: {}", agesPath, ex.getMessage());
            return AgesSnapshot.empty(agesPath.toString());
        }
    }

    private static AgeResolution resolveItemAge(AgesSnapshot ages, String itemId) {
        return resolveItemAge(ages, itemId, List.of());
    }

    private static AgeResolution resolveItemAge(AgesSnapshot ages, String itemId, Collection<String> itemTags) {
        String raw = itemId == null ? "" : itemId.trim();
        String id = normalizeId(raw);
        if (!ages.present()) {
            return AgeResolution.of(ages, id, -1, "unknown", "ages_missing");
        }
        if (raw.startsWith("#")) {
            String tagKey = normalizeId(raw.substring(1));
            Integer byTag = ages.tags().get(tagKey);
            if (byTag != null) {
                return AgeResolution.of(ages, "#" + tagKey, byTag, "tags", tagKey);
            }
            return AgeResolution.of(ages, "#" + tagKey, ages.fallbackAge(), "fallback_age", "fallback");
        }
        if (ages.exemptIds().contains(id)) {
            return AgeResolution.of(ages, id, 0, "exempt_items", id);
        }
        for (String glob : ages.exemptGlobs()) {
            if (globMatches(id, glob)) {
                return AgeResolution.of(ages, id, 0, "exempt_items", glob);
            }
        }
        Integer exact = ages.items().get(id);
        if (exact != null) {
            return AgeResolution.of(ages, id, exact, "items", id);
        }
        IndexedRule patHit = ages.patternIndex().match(id);
        if (patHit != null) {
            return AgeResolution.of(ages, id, patHit.age(), "patterns", patHit.pattern());
        }
        if (itemTags != null && !itemTags.isEmpty() && !ages.tags().isEmpty()) {
            for (String tag : itemTags) {
                String tagKey = normalizeId(tag.startsWith("#") ? tag.substring(1) : tag);
                Integer byTag = ages.tags().get(tagKey);
                if (byTag != null) {
                    return AgeResolution.of(ages, id, byTag, "tags", tagKey);
                }
            }
        }
        int colon = id.indexOf(':');
        if (colon > 0) {
            String ns = id.substring(0, colon);
            Integer byNs = ages.namespaces().get(ns);
            if (byNs != null) {
                return AgeResolution.of(ages, id, byNs, "namespaces", ns);
            }
        }
        return AgeResolution.of(ages, id, ages.fallbackAge(), "fallback_age", "fallback");
    }

    private static AgeResolution resolveNamespaceAge(AgesSnapshot ages, String modId) {
        String ns = modId.trim().toLowerCase(Locale.ROOT);
        if (!ages.present()) {
            return AgeResolution.of(ages, ns, -1, "unknown", "ages_missing");
        }
        Integer byNs = ages.namespaces().get(ns);
        if (byNs != null) {
            return AgeResolution.of(ages, ns, byNs, "namespaces", ns);
        }
        return AgeResolution.of(ages, ns, ages.fallbackAge(), "fallback_age", "fallback");
    }

    private static AgeResolution resolveDimensionAge(AgesSnapshot ages, String dimId) {
        String id = normalizeId(dimId);
        if (!ages.present()) {
            return AgeResolution.of(ages, id, -1, "unknown", "ages_missing");
        }
        Integer exact = ages.dimensions().get(id);
        if (exact != null) {
            return AgeResolution.of(ages, id, exact, "dimensions", id);
        }
        // Match AgeRules.dimensionAge() strictly: exact dimension match or fallback_age (no namespace fallback).
        return AgeResolution.of(ages, id, ages.fallbackAge(), "fallback_age", "fallback");
    }

    private static AgeResolution resolveStructureAge(AgesSnapshot ages, String structId) {
        return resolveStructureAge(ages, structId, List.of());
    }

    private static AgeResolution resolveStructureAge(AgesSnapshot ages, String structId, Collection<String> structTags) {
        String raw = structId == null ? "" : structId.trim();
        String id = normalizeId(raw);
        if (!ages.present()) {
            return AgeResolution.of(ages, id, -1, "unknown", "ages_missing");
        }
        if (raw.startsWith("#")) {
            String tagKey = normalizeId(raw.substring(1));
            Integer byTag = ages.structureTags().get(tagKey);
            if (byTag != null) {
                return AgeResolution.of(ages, "#" + tagKey, byTag, "structures.tags", tagKey);
            }
            return AgeResolution.of(ages, "#" + tagKey, ages.structureFallbackAge(), "structures.fallback_age", "fallback");
        }
        Integer exact = ages.structureIds().get(id);
        if (exact != null) {
            return AgeResolution.of(ages, id, exact, "structures.ids", id);
        }
        IndexedRule patHit = ages.structurePatternIndex().match(id);
        if (patHit != null) {
            return AgeResolution.of(ages, id, patHit.age(), "structures.patterns", patHit.pattern());
        }
        if (structTags != null && !structTags.isEmpty() && !ages.structureTags().isEmpty()) {
            for (String tag : structTags) {
                String tagKey = normalizeId(tag.startsWith("#") ? tag.substring(1) : tag);
                Integer byTag = ages.structureTags().get(tagKey);
                if (byTag != null) {
                    return AgeResolution.of(ages, id, byTag, "structures.tags", tagKey);
                }
            }
        }
        int colon = id.indexOf(':');
        if (colon > 0) {
            String ns = id.substring(0, colon);
            Integer byNs = ages.structureNamespaces().get(ns);
            if (byNs != null) {
                return AgeResolution.of(ages, id, byNs, "structures.namespaces", ns);
            }
        }
        return AgeResolution.of(ages, id, ages.structureFallbackAge(), "structures.fallback_age", "fallback");
    }

    private static JsonArray searchAges(AgesSnapshot ages, String keyword, int limit) {
        String q = keyword.toLowerCase(Locale.ROOT);
        JsonArray matches = new JsonArray();
        addAgeMapMatches(matches, ages, "namespace", ages.namespaces(), q, limit);
        addAgeMapMatches(matches, ages, "item", ages.items(), q, limit);
        addAgeMapMatches(matches, ages, "dimension", ages.dimensions(), q, limit);
        addAgeMapMatches(matches, ages, "tag", ages.tags(), q, limit);
        for (PatternRule pr : ages.patterns()) {
            if (matches.size() >= limit) {
                break;
            }
            if (pr.pattern().toLowerCase(Locale.ROOT).contains(q)) {
                matches.add(ageMatchObj("pattern", pr.pattern(), pr.age(), ages));
            }
        }
        addAgeMapMatches(matches, ages, "structure_id", ages.structureIds(), q, limit);
        addAgeMapMatches(matches, ages, "structure_namespace", ages.structureNamespaces(), q, limit);
        for (PatternRule pr : ages.structurePatterns()) {
            if (matches.size() >= limit) {
                break;
            }
            if (pr.pattern().toLowerCase(Locale.ROOT).contains(q)) {
                matches.add(ageMatchObj("structure_pattern", pr.pattern(), pr.age(), ages));
            }
        }
        return matches;
    }

    private static void addAgeMapMatches(JsonArray out, AgesSnapshot ages, String kind,
                                         Map<String, Integer> map, String q, int limit) {
        for (Map.Entry<String, Integer> e : map.entrySet()) {
            if (out.size() >= limit) {
                return;
            }
            if (e.getKey().toLowerCase(Locale.ROOT).contains(q)) {
                out.add(ageMatchObj(kind, e.getKey(), e.getValue(), ages));
            }
        }
    }

    private static JsonObject ageMatchObj(String kind, String key, int ageId, AgesSnapshot ages) {
        JsonObject o = new JsonObject();
        o.addProperty("kind", kind);
        o.addProperty("id", key);
        o.addProperty("ageId", ageId);
        AgeDef def = ages.byId().get(ageId);
        if (def != null) {
            o.addProperty("ageName", def.name());
            if (def.unlockQuestId() != null) {
                o.addProperty("unlockQuestId", def.unlockQuestId());
            }
        }
        return o;
    }

    private static boolean matchesAgeFilter(AgeDef def, String filter) {
        Integer asInt = parseIntSafe(filter);
        if (asInt != null) {
            return def.id() == asInt;
        }
        String lower = filter.toLowerCase(Locale.ROOT);
        return def.key().toLowerCase(Locale.ROOT).equals(lower)
                || def.name().toLowerCase(Locale.ROOT).contains(lower)
                || def.key().toLowerCase(Locale.ROOT).contains(lower);
    }

    private static JsonObject serializeAge(AgeDef def, AgesSnapshot ages, boolean full, int limit) {
        JsonObject o = new JsonObject();
        o.addProperty("id", def.id());
        o.addProperty("key", def.key());
        o.addProperty("name", def.name());
        o.addProperty("color", def.color());
        if (def.unlockQuestId() != null) {
            o.addProperty("unlockQuestId", def.unlockQuestId());
        }

        JsonObject counts = new JsonObject();
        counts.addProperty("mods", def.gatedMods().size());
        counts.addProperty("items", def.gatedItems().size());
        counts.addProperty("dimensions", def.gatedDimensions().size());
        counts.addProperty("tags", def.gatedTags().size());
        counts.addProperty("patterns", def.gatedPatterns().size());
        counts.addProperty("structureIds", def.gatedStructureIds().size());
        counts.addProperty("structureMods", def.gatedStructureMods().size());
        counts.addProperty("structurePatterns", def.gatedStructurePatterns().size());
        o.add("counts", counts);

        o.add("dimensions", toJsonStringArray(def.gatedDimensions()));
        if (full) {
            o.add("gatedMods", toJsonStringArrayCapped(def.gatedMods(), limit));
            o.add("gatedItems", toJsonStringArrayCapped(def.gatedItems(), limit));
            o.add("gatedTags", toJsonStringArray(def.gatedTags()));
            o.add("gatedPatterns", toJsonStringArrayCapped(def.gatedPatterns(), limit));
            o.add("gatedStructureIds", toJsonStringArrayCapped(def.gatedStructureIds(), limit));
            o.add("gatedStructureMods", toJsonStringArrayCapped(def.gatedStructureMods(), limit));
            o.add("gatedStructurePatterns", toJsonStringArrayCapped(def.gatedStructurePatterns(), limit));
        } else {
            o.add("sampleMods", toJsonStringArrayCapped(def.gatedMods(), 8));
        }
        return o;
    }

    // -------------------------------------------------------------------------
    // FTB Quests & OalgoCraft Quests Loading & Search
    // -------------------------------------------------------------------------

    private QuestsSnapshot getQuests(boolean reload) {
        QuestsSnapshot snap = cachedQuests;
        if (!reload && snap != null) {
            return snap;
        }
        synchronized (questsLock) {
            snap = cachedQuests;
            if (!reload && snap != null) {
                return snap;
            }
            snap = loadQuests(resolveGameDir());
            cachedQuests = snap;
            return snap;
        }
    }

    private static QuestsSnapshot loadQuests(Path gameDir) {
        List<String> rootsFound = new ArrayList<>();
        Map<String, String> langStrings = new HashMap<>();
        Map<String, List<String>> langLists = new HashMap<>();
        List<ChapterInfo> chapters = new ArrayList<>();
        List<QuestEntry> quests = new ArrayList<>();
        int[] parseErrors = new int[1];

        Path ftbRoot = gameDir.resolve("config").resolve("ftbquests").resolve("quests");
        Path directRoot = gameDir.resolve("quests");

        if (Files.isDirectory(ftbRoot)) {
            rootsFound.add(relPath(gameDir, ftbRoot));
            loadFtbLangFiles(ftbRoot.resolve("lang"), langStrings, langLists, parseErrors);
            loadFtbChapterFiles(ftbRoot, gameDir, langStrings, langLists, chapters, quests, parseErrors);
        }

        if (Files.isDirectory(directRoot)) {
            rootsFound.add(relPath(gameDir, directRoot));
            loadFtbLangFiles(directRoot.resolve("lang"), langStrings, langLists, parseErrors);
            // Generic quests/**/*.json5 or .snbt if someone places FTB Quests directly under quests/
            loadFtbChapterFiles(directRoot, gameDir, langStrings, langLists, chapters, quests, parseErrors);
            // OalgoCraft bilingual quests/content/*.json and quests/codex/*.json
            loadOalgoCraftContentQuests(directRoot.resolve("content"), gameDir, chapters, quests, parseErrors);
            loadOalgoCraftCodexQuests(directRoot.resolve("codex"), gameDir, chapters, quests, parseErrors);
        }

        chapters.sort(Comparator.comparingInt(ChapterInfo::orderIndex)
                .thenComparing(ChapterInfo::title));

        return new QuestsSnapshot(
                List.copyOf(rootsFound),
                List.copyOf(chapters),
                List.copyOf(quests),
                langStrings.size() + langLists.size(),
                parseErrors[0]
        );
    }

    private static boolean isQuestFile(Path p) {
        String name = p.getFileName().toString().toLowerCase(Locale.ROOT);
        return name.endsWith(".json5") || name.endsWith(".snbt") || name.endsWith(".json");
    }

    private static void loadFtbLangFiles(Path langDir, Map<String, String> langStrings,
                                         Map<String, List<String>> langLists, int[] parseErrors) {
        if (!Files.isDirectory(langDir)) {
            return;
        }
        List<Path> langFiles = listFilesRecursive(langDir, PackKnowledgeReader::isQuestFile);
        // Load non-en_us first so en_us wins on collisions.
        langFiles.sort(Comparator.comparing(p -> p.toString().toLowerCase(Locale.ROOT).contains("en_us") ? 1 : 0));
        for (Path p : langFiles) {
            try {
                String raw = readUtf8Bounded(p, MAX_TEXT_FILE_BYTES);
                JsonElement el = parseJson5OrSnbt(raw);
                if (!(el instanceof JsonObject obj)) {
                    continue;
                }
                for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                    JsonElement v = e.getValue();
                    if (v.isJsonPrimitive()) {
                        langStrings.put(e.getKey(), v.getAsString());
                    } else if (v.isJsonArray()) {
                        List<String> lines = new ArrayList<>();
                        for (JsonElement item : v.getAsJsonArray()) {
                            if (item.isJsonPrimitive()) {
                                lines.add(item.getAsString());
                            }
                        }
                        if (!lines.isEmpty()) {
                            langLists.put(e.getKey(), List.copyOf(lines));
                        }
                    }
                }
            } catch (Exception ex) {
                parseErrors[0]++;
                LOG.debug("Failed parsing quest lang {}: {}", p, ex.getMessage());
            }
        }
    }

    private static void loadFtbChapterFiles(Path root, Path gameDir, Map<String, String> langStrings,
                                            Map<String, List<String>> langLists, List<ChapterInfo> chapters,
                                            List<QuestEntry> quests, int[] parseErrors) {
        List<Path> files = listFilesRecursive(root, p -> {
            String norm = p.toString().replace('\\', '/').toLowerCase(Locale.ROOT);
            if (norm.contains("/lang/") || norm.contains("/content/") || norm.contains("/codex/")) {
                return false;
            }
            String name = p.getFileName().toString().toLowerCase(Locale.ROOT);
            if (name.equals("data.json5") || name.equals("data.snbt")
                    || name.equals("chapter_groups.json5") || name.equals("chapter_groups.snbt")) {
                return false;
            }
            return name.endsWith(".json5") || name.endsWith(".snbt");
        });
        files.sort(Comparator.comparing(Path::toString));

        for (Path p : files) {
            try {
                String raw = readUtf8Bounded(p, MAX_TEXT_FILE_BYTES);
                JsonElement el = parseJson5OrSnbt(raw);
                if (!(el instanceof JsonObject chObj) || !chObj.has("quests") || !chObj.get("quests").isJsonArray()) {
                    continue;
                }

                String chapterId = JsonUtil.getString(chObj, "id", "");
                String filename = JsonUtil.getString(chObj, "filename", stripExtension(p.getFileName().toString()));
                String group = JsonUtil.getString(chObj, "group", "");
                int orderIndex = JsonUtil.getInt(chObj, "order_index", 0);

                String chapterTitle = firstNonBlank(
                        langStrings.get("chapter." + chapterId + ".title"),
                        JsonUtil.getString(chObj, "title", null),
                        filename
                );
                String chapterSubtitle = firstNonBlank(
                        langStrings.get("chapter." + chapterId + ".subtitle"),
                        joinStringOrArray(chObj.get("subtitle")),
                        ""
                );

                List<String> tags = new ArrayList<>();
                addStringArray(chObj.get("tags"), tags);
                int chapterAge = inferAge(tags, filename);

                JsonArray questArr = chObj.getAsJsonArray("quests");
                String relFile = relPath(gameDir, p);
                chapters.add(new ChapterInfo(chapterId, filename, chapterTitle, chapterSubtitle,
                        group, chapterAge, orderIndex, questArr.size(), "ftbquests", relFile));

                for (JsonElement qe : questArr) {
                    if (!(qe instanceof JsonObject qObj)) {
                        continue;
                    }
                    String qId = JsonUtil.getString(qObj, "id", "");
                    String qTitle = firstNonBlank(
                            langStrings.get("quest." + qId + ".title"),
                            JsonUtil.getString(qObj, "title", null),
                            ""
                    );
                    String qSubtitle = firstNonBlank(
                            langStrings.get("quest." + qId + ".subtitle"),
                            JsonUtil.getString(qObj, "subtitle", null),
                            ""
                    );
                    String qDesc = firstNonBlank(
                            joinList(langLists.get("quest." + qId + ".quest_desc")),
                            langStrings.get("quest." + qId + ".quest_desc"),
                            joinStringOrArray(qObj.get("description")),
                            ""
                    );
                    String icon = extractItemId(qObj.get("icon"));
                    List<String> deps = new ArrayList<>();
                    addStringArray(qObj.get("dependencies"), deps);

                    List<String> tasks = extractFtbTasks(qObj.get("tasks"), langStrings);
                    List<String> rewards = extractFtbRewards(qObj.get("rewards"), langStrings);

                    if (qTitle.isEmpty() && !tasks.isEmpty()) {
                        qTitle = tasks.get(0);
                    }

                    quests.add(new QuestEntry(
                            qId,
                            chapterId,
                            filename,
                            chapterTitle,
                            qTitle,
                            qSubtitle,
                            qDesc,
                            icon,
                            chapterAge,
                            "ftbquests",
                            List.copyOf(deps),
                            List.copyOf(tasks),
                            List.copyOf(rewards)
                    ));
                }
            } catch (Exception ex) {
                parseErrors[0]++;
                LOG.debug("Failed parsing FTB chapter {}: {}", p, ex.getMessage());
            }
        }
    }

    private static void loadOalgoCraftContentQuests(Path contentDir, Path gameDir, List<ChapterInfo> chapters,
                                                    List<QuestEntry> quests, int[] parseErrors) {
        if (!Files.isDirectory(contentDir)) {
            return;
        }
        List<Path> files = listFilesRecursive(contentDir, p -> p.toString().toLowerCase(Locale.ROOT).endsWith(".json"));
        files.sort(Comparator.comparing(Path::toString));
        for (Path p : files) {
            try {
                JsonElement el = JsonParser.parseString(readUtf8Bounded(p, MAX_TEXT_FILE_BYTES));
                if (!(el instanceof JsonObject root) || !root.has("quests") || !root.get("quests").isJsonArray()) {
                    continue;
                }
                int age = JsonUtil.getInt(root, "age", 0);
                String key = JsonUtil.getString(root, "key", stripExtension(p.getFileName().toString()));
                String chTitle = JsonUtil.getString(root, "chapter_title", key);
                String chSub = JsonUtil.getString(root, "chapter_subtitle", "");
                JsonArray qArr = root.getAsJsonArray("quests");
                chapters.add(new ChapterInfo(key, stripExtension(p.getFileName().toString()), chTitle, chSub,
                        "content", age, age, qArr.size(), "oalgocraft_content", relPath(gameDir, p)));

                for (JsonElement qe : qArr) {
                    if (!(qe instanceof JsonObject qObj)) {
                        continue;
                    }
                    addJsonQuestEntry(qObj, key, stripExtension(p.getFileName().toString()), chTitle,
                            age, "oalgocraft_content", quests);
                }
            } catch (Exception ex) {
                parseErrors[0]++;
                LOG.debug("Failed parsing quest content {}: {}", p, ex.getMessage());
            }
        }
    }

    private static void loadOalgoCraftCodexQuests(Path codexDir, Path gameDir, List<ChapterInfo> chapters,
                                                  List<QuestEntry> quests, int[] parseErrors) {
        if (!Files.isDirectory(codexDir)) {
            return;
        }
        List<Path> files = listFilesRecursive(codexDir, p -> p.toString().toLowerCase(Locale.ROOT).endsWith(".json"));
        files.sort(Comparator.comparing(Path::toString));
        for (Path p : files) {
            try {
                JsonElement el = JsonParser.parseString(readUtf8Bounded(p, MAX_TEXT_FILE_BYTES));
                if (!(el instanceof JsonObject root) || !root.has("chapters") || !root.get("chapters").isJsonArray()) {
                    continue;
                }
                int age = JsonUtil.getInt(root, "age", 0);
                String fileStem = stripExtension(p.getFileName().toString());
                for (JsonElement ce : root.getAsJsonArray("chapters")) {
                    if (!(ce instanceof JsonObject chObj)) {
                        continue;
                    }
                    String slug = JsonUtil.getString(chObj, "slug", fileStem);
                    String chTitle = JsonUtil.getString(chObj, "title", slug);
                    JsonArray qArr = chObj.has("quests") && chObj.get("quests").isJsonArray()
                            ? chObj.getAsJsonArray("quests")
                            : new JsonArray();
                    chapters.add(new ChapterInfo(slug, fileStem, chTitle, "",
                            "codex", age, 100 + age, qArr.size(), "oalgocraft_codex", relPath(gameDir, p)));

                    for (JsonElement qe : qArr) {
                        if (!(qe instanceof JsonObject qObj)) {
                            continue;
                        }
                        int qAge = JsonUtil.getInt(qObj, "age", age);
                        addJsonQuestEntry(qObj, slug, fileStem, chTitle, qAge, "oalgocraft_codex", quests);
                    }
                }
            } catch (Exception ex) {
                parseErrors[0]++;
                LOG.debug("Failed parsing quest codex {}: {}", p, ex.getMessage());
            }
        }
    }

    private static void addJsonQuestEntry(JsonObject qObj, String chapterId, String chapterFile,
                                          String chapterTitle, int age, String source, List<QuestEntry> quests) {
        String id = firstNonBlank(JsonUtil.getString(qObj, "id", null), JsonUtil.getString(qObj, "key", null), "");
        String title = JsonUtil.getString(qObj, "title", id);
        String subtitle = JsonUtil.getString(qObj, "subtitle", "");
        String desc = joinStringOrArray(qObj.get("description"));
        String icon = extractItemId(qObj.get("icon"));
        List<String> deps = new ArrayList<>();
        addStringArray(qObj.get("dependencies"), deps);
        List<String> tasks = extractFtbTasks(qObj.get("tasks"), Map.of());
        List<String> rewards = extractFtbRewards(qObj.get("rewards"), Map.of());
        quests.add(new QuestEntry(id, chapterId, chapterFile, chapterTitle, title, subtitle, desc, icon,
                age, source, List.copyOf(deps), List.copyOf(tasks), List.copyOf(rewards)));
    }

    private static List<String> extractFtbTasks(JsonElement tasksEl, Map<String, String> langStrings) {
        if (!(tasksEl instanceof JsonArray arr)) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (!(el instanceof JsonObject t)) {
                continue;
            }
            String type = JsonUtil.getString(t, "type", "unknown");
            String id = JsonUtil.getString(t, "id", "");
            String title = firstNonBlank(langStrings.get("task." + id + ".title"), JsonUtil.getString(t, "title", null), "");
            String target = firstNonBlank(
                    extractItemId(t.get("item")),
                    JsonUtil.getString(t, "entity", null),
                    JsonUtil.getString(t, "dimension", null),
                    JsonUtil.getString(t, "biome", null),
                    JsonUtil.getString(t, "structure", null),
                    JsonUtil.getString(t, "advancement", null),
                    JsonUtil.getString(t, "stage", null),
                    JsonUtil.getString(t, "fluid", null),
                    JsonUtil.getString(t, "tag", null),
                    ""
            );
            long count = JsonUtil.getLong(t, "count", JsonUtil.getLong(t, "value", 0L));
            StringBuilder sb = new StringBuilder(type);
            if (!target.isEmpty()) {
                sb.append(':').append(target);
                if (count > 1) {
                    sb.append(" x").append(count);
                }
            } else if (count > 0 && !"checkmark".equals(type)) {
                sb.append(':').append(count);
            }
            if (!title.isEmpty() && !title.equals(target)) {
                sb.append(" (").append(title).append(')');
            }
            out.add(sb.toString());
        }
        return out;
    }

    private static List<String> extractFtbRewards(JsonElement rewardsEl, Map<String, String> langStrings) {
        if (!(rewardsEl instanceof JsonArray arr)) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (!(el instanceof JsonObject r)) {
                continue;
            }
            String type = JsonUtil.getString(r, "type", "unknown");
            String id = JsonUtil.getString(r, "id", "");
            String title = firstNonBlank(langStrings.get("reward." + id + ".title"), JsonUtil.getString(r, "title", null), "");
            String summary;
            switch (type) {
                case "item" -> {
                    String itemId = extractItemId(r.get("item"));
                    int count = JsonUtil.getInt(r, "count", 1);
                    summary = "item:" + itemId + (count > 1 ? " x" + count : "");
                }
                case "xp" -> summary = "xp:" + JsonUtil.getInt(r, "xp", 0);
                case "xp_levels" -> summary = "xp_levels:" + JsonUtil.getInt(r, "xp_levels", 0);
                case "command" -> summary = "command:" + JsonUtil.getString(r, "command", "");
                default -> {
                    String extra = firstNonBlank(
                            extractItemId(r.get("item")),
                            JsonUtil.getString(r, "command", null),
                            JsonUtil.getString(r, "stage", null),
                            ""
                    );
                    summary = extra.isEmpty() ? type : type + ":" + extra;
                }
            }
            if (!title.isEmpty() && !summary.contains(title)) {
                summary = summary + " (" + title + ")";
            }
            out.add(summary);
        }
        return out;
    }

    private static boolean matchesChapter(QuestEntry q, String chapterLower) {
        return q.chapterId().toLowerCase(Locale.ROOT).equals(chapterLower)
                || q.chapterFile().toLowerCase(Locale.ROOT).contains(chapterLower)
                || q.chapterTitle().toLowerCase(Locale.ROOT).contains(chapterLower);
    }

    private static int scoreQuest(QuestEntry q, String rawQuery, String[] terms) {
        String qLower = rawQuery.toLowerCase(Locale.ROOT);
        String idLower = q.id().toLowerCase(Locale.ROOT);
        String titleLower = q.title().toLowerCase(Locale.ROOT);
        String subLower = q.subtitle().toLowerCase(Locale.ROOT);
        String chLower = (q.chapterTitle() + " " + q.chapterFile()).toLowerCase(Locale.ROOT);
        String descLower = q.description().toLowerCase(Locale.ROOT);
        String iconLower = q.icon().toLowerCase(Locale.ROOT);
        String tasksLower = String.join(" ", q.tasks()).toLowerCase(Locale.ROOT);
        String rewardsLower = String.join(" ", q.rewards()).toLowerCase(Locale.ROOT);
        String combined = idLower + " " + titleLower + " " + subLower + " " + chLower
                + " " + descLower + " " + iconLower + " " + tasksLower + " " + rewardsLower;

        if (!containsAllTerms(combined, terms)) {
            return 0;
        }
        int score = sourceRankBoost(q.source());
        if (idLower.equals(qLower)) {
            score += 200;
        } else if (idLower.contains(qLower)) {
            score += 80;
        }
        if (titleLower.equals(qLower)) {
            score += 120;
        } else if (titleLower.contains(qLower)) {
            score += 55;
        }
        if (tasksLower.contains(qLower) || iconLower.contains(qLower)) {
            score += 70;
        }
        if (rewardsLower.contains(qLower)) {
            score += 50;
        }
        for (String t : terms) {
            if (titleLower.contains(t)) {
                score += 25;
            }
            if (tasksLower.contains(t) || iconLower.contains(t)) {
                score += 20;
            }
            if (rewardsLower.contains(t)) {
                score += 14;
            }
            if (chLower.contains(t) || subLower.contains(t)) {
                score += 8;
            }
            if (descLower.contains(t)) {
                score += 6;
            }
        }
        return score;
    }

    private static int sourceRankBoost(String source) {
        return switch (source) {
            case "ftbquests" -> 12;
            case "oalgocraft_content" -> 6;
            case "oalgocraft_codex" -> 4;
            default -> 2;
        };
    }

    // -------------------------------------------------------------------------
    // Guidebooks Lazy Index & Search
    // -------------------------------------------------------------------------

    private GuidesSnapshot getGuides(boolean reload) {
        GuidesSnapshot snap = cachedGuides;
        if (!reload && snap != null) {
            return snap;
        }
        synchronized (guidesLock) {
            snap = cachedGuides;
            if (!reload && snap != null) {
                return snap;
            }
            snap = buildGuidesIndex(resolveGameDir());
            cachedGuides = snap;
            return snap;
        }
    }

    private static GuidesSnapshot buildGuidesIndex(Path gameDir) {
        List<GuideDoc> docs = new ArrayList<>();
        Map<String, Integer> sourceCounts = new TreeMap<>();
        Map<String, Integer> formatCounts = new TreeMap<>();
        boolean[] truncated = new boolean[1];

        // 1. Standalone patchouli_books/
        Path patchouliDir = gameDir.resolve("patchouli_books");
        if (Files.isDirectory(patchouliDir)) {
            List<Path> files = listFilesRecursive(patchouliDir,
                    p -> p.toString().toLowerCase(Locale.ROOT).endsWith(".json"));
            Set<String> englishBases = new HashSet<>();
            for (Path p : files) {
                String rel = relPath(gameDir, p);
                if (rel.contains("/en_us/")) {
                    englishBases.add(rel.replace("/en_us/", "/<LOC>/"));
                }
            }
            for (Path p : files) {
                if (docs.size() >= MAX_GUIDE_DOCS) {
                    truncated[0] = true;
                    break;
                }
                String rel = relPath(gameDir, p);
                String locale = detectLocale(rel);
                if (!"en_us".equals(locale) && !"neutral".equals(locale)
                        && englishBases.contains(rel.replace("/" + locale + "/", "/<LOC>/"))) {
                    continue;
                }
                try {
                    String raw = readUtf8Bounded(p, MAX_TEXT_FILE_BYTES);
                    GuideDoc doc = parsePatchouliJson("pack", extractSegment(rel, 1), rel, locale, "patchouli_books", raw);
                    if (doc != null) {
                        addGuideDoc(docs, sourceCounts, formatCounts, doc);
                    }
                } catch (Exception ex) {
                    LOG.debug("Failed reading patchouli file {}: {}", p, ex.getMessage());
                }
            }
        }

        // 2. Standalone documentation/**/*.md
        Path docDir = gameDir.resolve("documentation");
        if (Files.isDirectory(docDir)) {
            List<Path> files = listFilesRecursive(docDir,
                    p -> p.toString().toLowerCase(Locale.ROOT).endsWith(".md"));
            for (Path p : files) {
                if (docs.size() >= MAX_GUIDE_DOCS) {
                    truncated[0] = true;
                    break;
                }
                String rel = relPath(gameDir, p);
                try {
                    String raw = readUtf8Bounded(p, MAX_TEXT_FILE_BYTES);
                    String title = extractMarkdownTitle(raw, stripExtension(p.getFileName().toString()));
                    String clean = cleanMarkdown(raw);
                    GuideDoc doc = new GuideDoc(title, "oalgocraft", "documentation", "markdown",
                            "en_us", "documentation", rel, boundText(clean));
                    addGuideDoc(docs, sourceCounts, formatCounts, doc);
                } catch (Exception ex) {
                    LOG.debug("Failed reading doc {}: {}", p, ex.getMessage());
                }
            }
        }

        // 3. Mod JARs: patchouli_books, guideme_guides, modonomicon
        int jarsScanned = 0;
        int jarsWithGuides = 0;
        Path modsDir = gameDir.resolve("mods");
        if (Files.isDirectory(modsDir) && docs.size() < MAX_GUIDE_DOCS) {
            List<Path> jars;
            try (Stream<Path> s = Files.list(modsDir)) {
                jars = s.filter(p -> Files.isRegularFile(p)
                                && p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".jar"))
                        .sorted()
                        .toList();
            } catch (IOException ex) {
                jars = List.of();
            }

            for (Path jarPath : jars) {
                if (docs.size() >= MAX_GUIDE_DOCS) {
                    truncated[0] = true;
                    break;
                }
                jarsScanned++;
                String jarName = jarPath.getFileName().toString();
                try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
                    List<ZipEntry> matchedEntries = new ArrayList<>();
                    Set<String> modonomiconMods = new HashSet<>();
                    Enumeration<? extends ZipEntry> entries = zf.entries();
                    while (entries.hasMoreElements()) {
                        ZipEntry ze = entries.nextElement();
                        if (ze.isDirectory()) {
                            continue;
                        }
                        String name = ze.getName();
                        if (name.contains("/patchouli_books/") && name.endsWith(".json")) {
                            if (PATCHOULI_JAR_PATH.matcher(name).matches()) {
                                matchedEntries.add(ze);
                            }
                        } else if (name.contains("/guideme_guides/") && name.endsWith(".md")) {
                            if (GUIDEME_JAR_PATH.matcher(name).matches()) {
                                matchedEntries.add(ze);
                            }
                        } else if (name.contains("/modonomicon/") && !name.contains("/font/") && name.endsWith(".json")) {
                            Matcher m = MODONOMICON_JAR_PATH.matcher(name);
                            if (m.matches()) {
                                matchedEntries.add(ze);
                                modonomiconMods.add(m.group(1));
                            }
                        }
                    }

                    if (matchedEntries.isEmpty()) {
                        continue;
                    }
                    jarsWithGuides++;

                    Map<String, Map<String, String>> modLangs = new HashMap<>();
                    for (String modId : modonomiconMods) {
                        Map<String, String> lang = loadZipLang(zf, "assets/" + modId + "/lang/en_us.json");
                        if (!lang.isEmpty()) {
                            modLangs.put(modId, lang);
                        }
                    }

                    // Prefer en_us when a book contains multiple locales
                    Set<String> englishBases = new HashSet<>();
                    for (ZipEntry ze : matchedEntries) {
                        String n = ze.getName();
                        if (n.contains("/en_us/")) {
                            englishBases.add(n.replace("/en_us/", "/<LOC>/"));
                        }
                    }

                    for (ZipEntry ze : matchedEntries) {
                        if (docs.size() >= MAX_GUIDE_DOCS) {
                            truncated[0] = true;
                            break;
                        }
                        String name = ze.getName();
                        String locale = detectLocale(name);
                        if (!"en_us".equals(locale) && !"neutral".equals(locale)) {
                            String normalized = name.replace("/" + locale + "/", "/<LOC>/");
                            if (englishBases.contains(normalized)) {
                                continue;
                            }
                        }
                        try {
                            Matcher mp = PATCHOULI_JAR_PATH.matcher(name);
                            if (mp.matches()) {
                                String raw = readZipUtf8Bounded(zf, ze, MAX_TEXT_FILE_BYTES);
                                GuideDoc doc = parsePatchouliJson(mp.group(1), mp.group(2),
                                        jarName + "!" + name, locale, "mod_jar", raw);
                                if (doc != null) {
                                    addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                }
                                continue;
                            }
                            Matcher mg = GUIDEME_JAR_PATH.matcher(name);
                            if (mg.matches()) {
                                String raw = readZipUtf8Bounded(zf, ze, MAX_TEXT_FILE_BYTES);
                                String fallbackTitle = stripExtension(lastSegment(name));
                                String title = extractMarkdownTitle(raw, fallbackTitle);
                                GuideDoc doc = new GuideDoc(title, mg.group(1), mg.group(2), "guideme",
                                        locale, "mod_jar", jarName + "!" + name, boundText(cleanMarkdown(raw)));
                                addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                continue;
                            }
                            Matcher mm = MODONOMICON_JAR_PATH.matcher(name);
                            if (mm.matches()) {
                                String raw = readZipUtf8Bounded(zf, ze, MAX_TEXT_FILE_BYTES);
                                Map<String, String> lang = modLangs.getOrDefault(mm.group(1), Map.of());
                                String bookName = mm.group(2) != null ? mm.group(2) : "default";
                                GuideDoc doc = parseModonomiconJson(mm.group(1), bookName,
                                        jarName + "!" + name, locale, raw, lang);
                                if (doc != null) {
                                    addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                }
                            }
                        } catch (Exception ex) {
                            LOG.debug("Failed reading guide entry {} in {}: {}", name, jarName, ex.getMessage());
                        }
                    }
                } catch (Exception ex) {
                    LOG.debug("Skipping unreadable jar {}: {}", jarName, ex.getMessage());
                }
            }
        }

        return new GuidesSnapshot(
                List.copyOf(docs),
                Collections.unmodifiableMap(sourceCounts),
                Collections.unmodifiableMap(formatCounts),
                jarsScanned,
                jarsWithGuides,
                truncated[0]
        );
    }

    private static void addGuideDoc(List<GuideDoc> docs, Map<String, Integer> sourceCounts,
                                    Map<String, Integer> formatCounts, GuideDoc doc) {
        if (doc.text().isBlank() && doc.title().isBlank()) {
            return;
        }
        docs.add(doc);
        sourceCounts.merge(doc.source(), 1, Integer::sum);
        formatCounts.merge(doc.format(), 1, Integer::sum);
    }

    private static GuideDoc parsePatchouliJson(String modId, String book, String path,
                                               String locale, String source, String raw) {
        JsonElement el = parseJson5OrSnbt(raw);
        if (!(el instanceof JsonObject obj)) {
            return null;
        }
        String fallbackTitle = stripExtension(lastSegment(path));
        String title = firstNonBlank(
                JsonUtil.getString(obj, "name", null),
                JsonUtil.getString(obj, "title", null),
                fallbackTitle
        );
        StringBuilder sb = new StringBuilder();
        appendIfPresent(sb, JsonUtil.getString(obj, "landing_text", null));
        appendIfPresent(sb, JsonUtil.getString(obj, "description", null));
        appendIfPresent(sb, JsonUtil.getString(obj, "subtitle", null));
        appendIfPresent(sb, JsonUtil.getString(obj, "text", null));
        if (obj.has("pages") && obj.get("pages").isJsonArray()) {
            for (JsonElement pe : obj.getAsJsonArray("pages")) {
                if (pe.isJsonPrimitive()) {
                    appendIfPresent(sb, pe.getAsString());
                } else if (pe instanceof JsonObject page) {
                    appendIfPresent(sb, JsonUtil.getString(page, "title", null));
                    appendIfPresent(sb, JsonUtil.getString(page, "text", null));
                    appendIfPresent(sb, JsonUtil.getString(page, "item", null));
                    appendIfPresent(sb, JsonUtil.getString(page, "recipe", null));
                }
            }
        }
        String clean = cleanGuideFormatting(sb.toString());
        if (clean.isEmpty() && title.equals(fallbackTitle)) {
            return null;
        }
        return new GuideDoc(cleanGuideFormatting(title), modId, book, "patchouli", locale, source, path,
                boundText(clean));
    }

    private static GuideDoc parseModonomiconJson(String modId, String book, String path,
                                                 String locale, String raw, Map<String, String> lang) {
        JsonElement el = parseJson5OrSnbt(raw);
        if (!(el instanceof JsonObject obj)) {
            return null;
        }
        String fallbackTitle = stripExtension(lastSegment(path));
        String title = resolveLang(firstNonBlank(JsonUtil.getString(obj, "name", null), fallbackTitle), lang);
        StringBuilder sb = new StringBuilder();
        appendIfPresent(sb, resolveLang(JsonUtil.getString(obj, "description", null), lang));
        appendIfPresent(sb, resolveLang(JsonUtil.getString(obj, "tooltip", null), lang));
        if (obj.has("pages") && obj.get("pages").isJsonArray()) {
            for (JsonElement pe : obj.getAsJsonArray("pages")) {
                if (!(pe instanceof JsonObject page)) {
                    continue;
                }
                appendIfPresent(sb, resolveLang(JsonUtil.getString(page, "title", null), lang));
                appendIfPresent(sb, resolveLang(JsonUtil.getString(page, "text", null), lang));
                if (page.has("item") && page.get("item").isJsonObject()) {
                    appendIfPresent(sb, JsonUtil.getString(page.getAsJsonObject("item"), "id", null));
                }
            }
        }
        String clean = cleanGuideFormatting(sb.toString());
        if (clean.isEmpty()) {
            return null;
        }
        return new GuideDoc(cleanGuideFormatting(title), modId, book, "modonomicon", locale, "mod_jar", path,
                boundText(clean));
    }

    private static Map<String, String> loadZipLang(ZipFile zf, String entryName) {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            return Map.of();
        }
        try {
            JsonElement el = JsonParser.parseString(readZipUtf8Bounded(zf, ze, MAX_TEXT_FILE_BYTES));
            if (!(el instanceof JsonObject obj)) {
                return Map.of();
            }
            Map<String, String> out = new HashMap<>();
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                if (e.getValue().isJsonPrimitive()) {
                    out.put(e.getKey(), e.getValue().getAsString());
                }
            }
            return out;
        } catch (Exception ex) {
            return Map.of();
        }
    }

    private static String resolveLang(String value, Map<String, String> lang) {
        if (value == null || value.isBlank()) {
            return "";
        }
        return lang.getOrDefault(value, value);
    }

    private static int scoreGuide(GuideDoc doc, String rawQuery, String[] terms) {
        String qLower = rawQuery.toLowerCase(Locale.ROOT);
        String titleLower = doc.title().toLowerCase(Locale.ROOT);
        String textLower = doc.text().toLowerCase(Locale.ROOT);
        String metaLower = (doc.modId() + " " + doc.book() + " " + doc.path()).toLowerCase(Locale.ROOT);
        String combined = titleLower + " " + metaLower + " " + textLower;
        if (!containsAllTerms(combined, terms)) {
            return 0;
        }
        int score = 1;
        if (titleLower.equals(qLower)) {
            score += 120;
        } else if (titleLower.contains(qLower)) {
            score += 60;
        }
        if (textLower.contains(qLower)) {
            score += 25;
        }
        if ("en_us".equals(doc.locale())) {
            score += 5;
        }
        for (String t : terms) {
            if (titleLower.contains(t)) {
                score += 24;
            }
            if (metaLower.contains(t)) {
                score += 10;
            }
            score += Math.min(12, countOccurrences(textLower, t) * 2);
        }
        return score;
    }

    private static String buildExcerpt(String text, String[] terms, int maxChars) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (text.length() <= maxChars) {
            return text;
        }
        int hit = -1;
        String lower = text.toLowerCase(Locale.ROOT);
        for (String t : terms) {
            int idx = lower.indexOf(t);
            if (idx >= 0 && (hit < 0 || idx < hit)) {
                hit = idx;
            }
        }
        int start = 0;
        if (hit > maxChars / 3) {
            start = Math.max(0, hit - maxChars / 3);
            int space = text.indexOf(' ', start);
            if (space > start && space < hit) {
                start = space + 1;
            }
        }
        int end = Math.min(text.length(), start + maxChars);
        if (end < text.length()) {
            int lastSpace = text.lastIndexOf(' ', end);
            if (lastSpace > start + maxChars / 2) {
                end = lastSpace;
            }
        }
        StringBuilder sb = new StringBuilder();
        if (start > 0) {
            sb.append("...");
        }
        sb.append(text, start, end);
        if (end < text.length()) {
            sb.append("...");
        }
        return sb.toString().trim();
    }

    // -------------------------------------------------------------------------
    // KubeJS Script Index & Recipe Override Search
    // -------------------------------------------------------------------------

    private KubeJsSnapshot getKubeJs(boolean reload) {
        KubeJsSnapshot snap = cachedKubeJs;
        if (!reload && snap != null) {
            return snap;
        }
        synchronized (kubejsLock) {
            snap = cachedKubeJs;
            if (!reload && snap != null) {
                return snap;
            }
            snap = loadKubeJs(resolveGameDir());
            cachedKubeJs = snap;
            return snap;
        }
    }

    private static KubeJsSnapshot loadKubeJs(Path gameDir) {
        Path kubeDir = gameDir.resolve("kubejs");
        if (!Files.isDirectory(kubeDir)) {
            return new KubeJsSnapshot(false, List.of(), Map.of());
        }
        List<Path> files = listFilesRecursive(kubeDir,
                p -> p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".js"));
        files.sort(Comparator.comparing(Path::toString));

        List<KubeJsScript> scripts = new ArrayList<>();
        Map<String, Integer> scopeCounts = new TreeMap<>();

        for (Path p : files) {
            String rel = relPath(gameDir, p);
            String scope = detectKubeJsScope(rel);
            scopeCounts.merge(scope, 1, Integer::sum);
            try {
                long bytes = Files.size(p);
                String raw = readUtf8Bounded(p, MAX_TEXT_FILE_BYTES);
                List<String> lines = raw.lines().toList();
                Set<String> actions = new LinkedHashSet<>();
                for (String line : lines) {
                    String action = detectRecipeAction(line);
                    if (action != null) {
                        actions.add(action);
                    }
                }
                scripts.add(new KubeJsScript(rel, p.getFileName().toString(), scope, bytes, lines.size(),
                        List.copyOf(actions), lines));
            } catch (Exception ex) {
                LOG.debug("Failed reading KubeJS script {}: {}", p, ex.getMessage());
                scripts.add(new KubeJsScript(rel, p.getFileName().toString(), scope, 0L, 0,
                        List.of(), List.of()));
            }
        }
        return new KubeJsSnapshot(true, List.copyOf(scripts), Collections.unmodifiableMap(scopeCounts));
    }

    private static String detectKubeJsScope(String relativePath) {
        String norm = relativePath.replace('\\', '/').toLowerCase(Locale.ROOT);
        if (norm.contains("kubejs/server_scripts/")) {
            return "server_scripts";
        }
        if (norm.contains("kubejs/startup_scripts/")) {
            return "startup_scripts";
        }
        if (norm.contains("kubejs/client_scripts/")) {
            return "client_scripts";
        }
        return "other";
    }

    private static boolean scopeMatches(String scriptScope, String filter) {
        if (filter == null || filter.isEmpty() || "all".equals(filter)) {
            return true;
        }
        if ("recipes".equals(filter)) {
            return RECIPE_SCOPES.contains(scriptScope);
        }
        return scriptScope.equalsIgnoreCase(filter);
    }

    private static String detectRecipeAction(String line) {
        String trimmed = line.trim();
        if (trimmed.isEmpty() || trimmed.startsWith("//") || trimmed.startsWith("*") || trimmed.startsWith("/*")) {
            return null;
        }
        for (RecipeActionRule rule : RECIPE_ACTION_RULES) {
            if (rule.pattern().matcher(trimmed).find()) {
                return rule.action();
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // Lenient JSON5 / SNBT Recursive-Descent Parser
    // -------------------------------------------------------------------------

    private static final class LenientParser {
        private final String s;
        private final int n;
        private int i;
        private int depth;

        LenientParser(String input) {
            this.s = (!input.isEmpty() && input.charAt(0) == '\uFEFF') ? input.substring(1) : input;
            this.n = this.s.length();
        }

        JsonElement parseValue() {
            skipWhitespaceAndComments();
            if (i >= n) {
                return JsonNull.INSTANCE;
            }
            if (++depth > MAX_JSON_DEPTH) {
                throw new IllegalArgumentException("Maximum nesting depth exceeded (" + MAX_JSON_DEPTH + ")");
            }
            try {
                char c = s.charAt(i);
                return switch (c) {
                    case '{' -> parseObject();
                    case '[' -> parseArray();
                    case '"', '\'' -> new JsonPrimitive(parseQuotedString(c));
                    default -> parseScalarOrBareString();
                };
            } finally {
                depth--;
            }
        }

        private JsonObject parseObject() {
            i++; // '{'
            JsonObject obj = new JsonObject();
            while (true) {
                skipWhitespaceAndComments();
                if (i >= n) {
                    break;
                }
                if (s.charAt(i) == '}') {
                    i++;
                    break;
                }
                String key = parseKey();
                skipWhitespaceAndComments();
                if (i < n && (s.charAt(i) == ':' || s.charAt(i) == '=')) {
                    i++;
                }
                JsonElement val = parseValue();
                obj.add(key, val);
                skipWhitespaceAndComments();
                if (i < n && s.charAt(i) == ',') {
                    i++;
                }
            }
            return obj;
        }

        private JsonArray parseArray() {
            i++; // '['
            JsonArray arr = new JsonArray();
            skipWhitespaceAndComments();
            // Handle SNBT typed array prefixes: [I; ...], [L; ...], [B; ...]
            if (i + 1 < n && (s.charAt(i) == 'I' || s.charAt(i) == 'L' || s.charAt(i) == 'B')
                    && s.charAt(i + 1) == ';') {
                i += 2;
            }
            while (true) {
                skipWhitespaceAndComments();
                if (i >= n) {
                    break;
                }
                if (s.charAt(i) == ']') {
                    i++;
                    break;
                }
                arr.add(parseValue());
                skipWhitespaceAndComments();
                if (i < n && s.charAt(i) == ',') {
                    i++;
                }
            }
            return arr;
        }

        private String parseKey() {
            skipWhitespaceAndComments();
            if (i >= n) {
                return "";
            }
            char c = s.charAt(i);
            if (c == '"' || c == '\'') {
                return parseQuotedString(c);
            }
            int start = i;
            while (i < n) {
                char ch = s.charAt(i);
                if (ch == ':' || ch == '=' || ch == '}' || ch == ',' || Character.isWhitespace(ch)) {
                    break;
                }
                i++;
            }
            return s.substring(start, i);
        }

        private String parseQuotedString(char quote) {
            i++; // opening quote
            StringBuilder sb = new StringBuilder();
            while (i < n) {
                char c = s.charAt(i++);
                if (c == quote) {
                    return sb.toString();
                }
                if (c == '\\' && i < n) {
                    char esc = s.charAt(i++);
                    switch (esc) {
                        case 'n' -> sb.append('\n');
                        case 'r' -> sb.append('\r');
                        case 't' -> sb.append('\t');
                        case 'b' -> sb.append('\b');
                        case 'f' -> sb.append('\f');
                        case '\\' -> sb.append('\\');
                        case '/' -> sb.append('/');
                        case '"' -> sb.append('"');
                        case '\'' -> sb.append('\'');
                        case '\n' -> { /* line continuation */ }
                        case '\r' -> {
                            if (i < n && s.charAt(i) == '\n') {
                                i++;
                            }
                        }
                        case 'u' -> {
                            if (i + 4 <= n) {
                                String hex = s.substring(i, i + 4);
                                try {
                                    sb.append((char) Integer.parseInt(hex, 16));
                                    i += 4;
                                } catch (NumberFormatException ex) {
                                    sb.append("\\u");
                                }
                            } else {
                                sb.append("\\u");
                            }
                        }
                        default -> sb.append(esc);
                    }
                } else {
                    sb.append(c);
                }
            }
            return sb.toString();
        }

        private JsonElement parseScalarOrBareString() {
            int start = i;
            while (i < n) {
                char c = s.charAt(i);
                if (c == ',' || c == '}' || c == ']' || c == '\n' || c == '\r') {
                    break;
                }
                if (c == '/' && i + 1 < n && (s.charAt(i + 1) == '/' || s.charAt(i + 1) == '*')) {
                    break;
                }
                i++;
            }
            String token = s.substring(start, i).trim();
            if (token.isEmpty()) {
                return JsonNull.INSTANCE;
            }
            return switch (token) {
                case "true", "TRUE" -> new JsonPrimitive(true);
                case "false", "FALSE" -> new JsonPrimitive(false);
                case "null", "NULL" -> JsonNull.INSTANCE;
                case "NaN" -> new JsonPrimitive(Double.NaN);
                case "Infinity", "+Infinity" -> new JsonPrimitive(Double.POSITIVE_INFINITY);
                case "-Infinity" -> new JsonPrimitive(Double.NEGATIVE_INFINITY);
                default -> parseNumberOrString(token);
            };
        }

        private static JsonElement parseNumberOrString(String token) {
            if (token.startsWith("0x") || token.startsWith("0X")
                    || token.startsWith("-0x") || token.startsWith("-0X")) {
                try {
                    return new JsonPrimitive(Long.decode(token));
                } catch (NumberFormatException ignored) {
                    return new JsonPrimitive(token);
                }
            }
            String stripped = token;
            char last = token.charAt(token.length() - 1);
            boolean hasIntSuffix = last == 'L' || last == 'l' || last == 'b' || last == 'B'
                    || last == 's' || last == 'S';
            boolean hasFloatSuffix = last == 'd' || last == 'D' || last == 'f' || last == 'F';
            if ((hasIntSuffix || hasFloatSuffix) && token.length() > 1) {
                stripped = token.substring(0, token.length() - 1);
            }
            if (!stripped.isEmpty()) {
                char first = stripped.charAt(0);
                boolean looksNumeric = (first >= '0' && first <= '9') || first == '-' || first == '+' || first == '.';
                if (looksNumeric) {
                    try {
                        if (!hasFloatSuffix && stripped.indexOf('.') < 0
                                && stripped.indexOf('e') < 0 && stripped.indexOf('E') < 0) {
                            return new JsonPrimitive(Long.parseLong(stripped));
                        }
                        return new JsonPrimitive(Double.parseDouble(stripped));
                    } catch (NumberFormatException ignored) {
                        // Fall through to bare string
                    }
                }
            }
            return new JsonPrimitive(token);
        }

        private void skipWhitespaceAndComments() {
            while (i < n) {
                char c = s.charAt(i);
                if (Character.isWhitespace(c)) {
                    i++;
                } else if (c == '/' && i + 1 < n && s.charAt(i + 1) == '/') {
                    i += 2;
                    while (i < n && s.charAt(i) != '\n') {
                        i++;
                    }
                } else if (c == '/' && i + 1 < n && s.charAt(i + 1) == '*') {
                    i += 2;
                    while (i + 1 < n && !(s.charAt(i) == '*' && s.charAt(i + 1) == '/')) {
                        i++;
                    }
                    i = Math.min(n, i + 2);
                } else {
                    break;
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Generic Helpers
    // -------------------------------------------------------------------------

    private Path resolveGameDir() {
        if (explicitGameDir != null) {
            return explicitGameDir;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.gameDirectory != null) {
                return mc.gameDirectory.toPath();
            }
        } catch (Throwable ignored) {
            // Headless unit test or early class loading
        }
        return Path.of("").toAbsolutePath();
    }

    private static List<Path> listFilesRecursive(Path dir, java.util.function.Predicate<Path> filter) {
        if (!Files.isDirectory(dir)) {
            return List.of();
        }
        try (Stream<Path> s = Files.walk(dir)) {
            return new ArrayList<>(s.filter(Files::isRegularFile).filter(filter).toList());
        } catch (IOException ex) {
            return List.of();
        }
    }

    private static int countFilesWithExtension(Path dir, String extLower) {
        if (!Files.isDirectory(dir)) {
            return 0;
        }
        try (Stream<Path> s = Files.walk(dir)) {
            return (int) s.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(extLower))
                    .count();
        } catch (IOException ex) {
            return 0;
        }
    }

    private static String readUtf8Bounded(Path path, int maxBytes) throws IOException {
        try (InputStream in = Files.newInputStream(path)) {
            return readStreamUtf8Bounded(in, maxBytes);
        }
    }

    private static String readZipUtf8Bounded(ZipFile zf, ZipEntry ze, int maxBytes) throws IOException {
        try (InputStream in = zf.getInputStream(ze)) {
            return readStreamUtf8Bounded(in, maxBytes);
        }
    }

    private static String readStreamUtf8Bounded(InputStream in, int maxBytes) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int remaining = maxBytes;
        int read;
        while (remaining > 0 && (read = in.read(buf, 0, Math.min(buf.length, remaining))) != -1) {
            out.write(buf, 0, read);
            remaining -= read;
        }
        return out.toString(StandardCharsets.UTF_8);
    }

    private static long safeMtime(Path path) {
        try {
            return Files.isRegularFile(path) ? Files.getLastModifiedTime(path).toMillis() : -1L;
        } catch (IOException ex) {
            return -1L;
        }
    }

    private static Map<String, Integer> readIntMap(JsonElement el) {
        if (!(el instanceof JsonObject obj)) {
            return Map.of();
        }
        Map<String, Integer> out = new TreeMap<>();
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            if (e.getKey().startsWith("_")) {
                continue;
            }
            if (e.getValue().isJsonPrimitive() && e.getValue().getAsJsonPrimitive().isNumber()) {
                out.put(e.getKey().toLowerCase(Locale.ROOT), e.getValue().getAsInt());
            }
        }
        return Collections.unmodifiableMap(out);
    }

    private static PatternIndex readPatternIndex(JsonElement el) {
        if (!(el instanceof JsonArray arr)) {
            return PatternIndex.EMPTY;
        }
        List<PatternRule> allRules = new ArrayList<>();
        Map<String, IndexedRule> literals = new HashMap<>();
        Map<String, List<IndexedRule>> byNsLists = new HashMap<>();
        List<IndexedRule> globals = new ArrayList<>();
        int order = 0;
        for (JsonElement item : arr) {
            if (!(item instanceof JsonObject obj)) {
                continue;
            }
            String rawGlob = JsonUtil.getString(obj, "pattern", null);
            int age = JsonUtil.getInt(obj, "age", -1);
            if (rawGlob == null || rawGlob.isBlank() || age < 0) {
                continue;
            }
            String glob = normalizeGlob(rawGlob);
            allRules.add(new PatternRule(glob, age));
            IndexedRule rule = new IndexedRule(order++, glob, age);
            if (!hasWildcard(glob)) {
                literals.putIfAbsent(glob, rule);
            } else {
                int colon = glob.indexOf(':');
                String ns = colon > 0 ? glob.substring(0, colon) : "";
                if (ns.isEmpty() || hasWildcard(ns)) {
                    globals.add(rule);
                } else {
                    byNsLists.computeIfAbsent(ns, k -> new ArrayList<>()).add(rule);
                }
            }
        }
        Map<String, IndexedRule[]> byNs = new HashMap<>(byNsLists.size() * 2 + 1);
        for (Map.Entry<String, List<IndexedRule>> e : byNsLists.entrySet()) {
            byNs.put(e.getKey(), e.getValue().toArray(IndexedRule[]::new));
        }
        return new PatternIndex(
                List.copyOf(allRules),
                Map.copyOf(literals),
                Collections.unmodifiableMap(byNs),
                globals.toArray(IndexedRule[]::new)
        );
    }

    private static String normalizeId(String raw) {
        if (raw == null) {
            return "";
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if (lower.isEmpty()) {
            return "";
        }
        return lower.indexOf(':') >= 0 ? lower : "minecraft:" + lower;
    }

    private static String normalizeGlob(String raw) {
        if (raw == null) {
            return "";
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if (lower.isEmpty()) {
            return "";
        }
        return lower.indexOf(':') >= 0 ? lower : "*:" + lower;
    }

    private static boolean hasWildcard(String s) {
        return s.indexOf('*') >= 0 || s.indexOf('?') >= 0;
    }

    /** Zero-allocation ASCII-lowercased glob matcher supporting {@code *} and {@code ?}. */
    static boolean globMatches(String text, String pattern) {
        int ti = 0;
        int pi = 0;
        int starIdx = -1;
        int matchIdx = 0;
        int tLen = text.length();
        int pLen = pattern.length();
        while (ti < tLen) {
            if (pi < pLen && (pattern.charAt(pi) == '?' || pattern.charAt(pi) == text.charAt(ti))) {
                ti++;
                pi++;
            } else if (pi < pLen && pattern.charAt(pi) == '*') {
                starIdx = pi++;
                matchIdx = ti;
            } else if (starIdx >= 0) {
                pi = starIdx + 1;
                ti = ++matchIdx;
            } else {
                return false;
            }
        }
        while (pi < pLen && pattern.charAt(pi) == '*') {
            pi++;
        }
        return pi == pLen;
    }

    private static void addStringArray(JsonElement el, java.util.Collection<String> target) {
        if (!(el instanceof JsonArray arr)) {
            return;
        }
        for (JsonElement item : arr) {
            String s = asString(item);
            if (s != null && !s.isBlank()) {
                target.add(s);
            }
        }
    }

    private static String extractItemId(JsonElement el) {
        if (el == null || el.isJsonNull()) {
            return "";
        }
        if (el.isJsonPrimitive()) {
            return el.getAsString();
        }
        if (el instanceof JsonObject obj) {
            return firstNonBlank(
                    JsonUtil.getString(obj, "id", null),
                    JsonUtil.getString(obj, "item", null),
                    JsonUtil.getString(obj, "tag", null),
                    ""
            );
        }
        return "";
    }

    private static String joinStringOrArray(JsonElement el) {
        if (el == null || el.isJsonNull()) {
            return "";
        }
        if (el.isJsonPrimitive()) {
            return el.getAsString();
        }
        if (el instanceof JsonArray arr) {
            List<String> parts = new ArrayList<>();
            for (JsonElement item : arr) {
                if (item.isJsonPrimitive()) {
                    parts.add(item.getAsString());
                }
            }
            return String.join(" ", parts);
        }
        return "";
    }

    private static String joinList(List<String> list) {
        return (list == null || list.isEmpty()) ? "" : String.join(" ", list);
    }

    private static int inferAge(List<String> tags, String filename) {
        for (String tag : tags) {
            Matcher m = AGE_TAG_PATTERN.matcher(tag.trim());
            if (m.matches()) {
                Integer parsed = parseIntSafe(m.group(1));
                if (parsed != null) {
                    return parsed;
                }
            }
        }
        if (filename != null && filename.length() >= 2
                && Character.isDigit(filename.charAt(0)) && Character.isDigit(filename.charAt(1))) {
            Integer parsed = parseIntSafe(filename.substring(0, 2));
            if (parsed != null && parsed >= 1 && parsed <= 99) {
                return parsed;
            }
        }
        return 0;
    }

    private static String detectLocale(String path) {
        String lower = path.replace('\\', '/').toLowerCase(Locale.ROOT);
        if (lower.contains("/en_us/")) {
            return "en_us";
        }
        Matcher m = LOCALE_PATH_PATTERN.matcher(lower);
        return m.find() ? m.group(1) : "neutral";
    }

    private static String extractMarkdownTitle(String raw, String fallback) {
        for (String line : raw.lines().toList()) {
            String trimmed = line.trim();
            if (trimmed.startsWith("#")) {
                String t = trimmed.replaceFirst("^#+\\s*", "").trim();
                if (!t.isEmpty()) {
                    return t;
                }
            }
        }
        return fallback;
    }

    private static String cleanMarkdown(String raw) {
        String noFrontMatter = raw;
        if (raw.startsWith("---")) {
            int end = raw.indexOf("\n---", 3);
            if (end > 0) {
                noFrontMatter = raw.substring(end + 4);
            }
        }
        String text = MARKDOWN_LINK.matcher(noFrontMatter).replaceAll("$1");
        text = text.replace('`', ' ').replaceAll("[#*_>]+", " ");
        return MULTI_SPACE.matcher(text).replaceAll(" ").trim();
    }

    private static String cleanGuideFormatting(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        String text = PATCHOULI_FORMAT.matcher(raw).replaceAll(" ");
        text = MODONOMICON_COLOR.matcher(text).replaceAll("");
        text = MARKDOWN_LINK.matcher(text).replaceAll("$1");
        text = text.replace("\\n", " ").replace("**", "").replace("__", "");
        return MULTI_SPACE.matcher(text).replaceAll(" ").trim();
    }

    private static void appendIfPresent(StringBuilder sb, String text) {
        if (text != null && !text.isBlank()) {
            if (!sb.isEmpty()) {
                sb.append(' ');
            }
            sb.append(text.trim());
        }
    }

    private static String boundText(String text) {
        return text.length() <= MAX_GUIDE_TEXT_CHARS ? text : text.substring(0, MAX_GUIDE_TEXT_CHARS);
    }

    private static String[] tokenize(String query) {
        if (query == null || query.isBlank()) {
            return new String[0];
        }
        String[] raw = WHITESPACE_SPLIT.split(query.trim().toLowerCase(Locale.ROOT));
        List<String> out = new ArrayList<>(raw.length);
        for (String tok : raw) {
            if (!tok.isEmpty()) {
                out.add(tok);
            }
        }
        return out.toArray(new String[0]);
    }

    private static boolean containsAllTerms(String haystackLower, String[] terms) {
        for (String t : terms) {
            if (!haystackLower.contains(t)) {
                return false;
            }
        }
        return true;
    }

    private static int countOccurrences(String haystack, String needle) {
        if (needle.isEmpty()) {
            return 0;
        }
        int count = 0;
        int idx = 0;
        while ((idx = haystack.indexOf(needle, idx)) >= 0 && count < 10) {
            count++;
            idx += needle.length();
        }
        return count;
    }

    private static String relPath(Path base, Path target) {
        try {
            return base.toAbsolutePath().normalize().relativize(target.toAbsolutePath().normalize())
                    .toString().replace('\\', '/');
        } catch (IllegalArgumentException ex) {
            return target.toString().replace('\\', '/');
        }
    }

    private static String extractSegment(String slashPath, int index) {
        String[] parts = slashPath.split("/");
        return (index >= 0 && index < parts.length) ? parts[index] : "default";
    }

    private static String lastSegment(String slashPath) {
        int idx = slashPath.lastIndexOf('/');
        return idx >= 0 ? slashPath.substring(idx + 1) : slashPath;
    }

    private static String stripExtension(String name) {
        int dot = name.lastIndexOf('.');
        return dot > 0 ? name.substring(0, dot) : name;
    }

    private static String asString(JsonElement el) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return null;
        }
        return el.getAsString();
    }

    private static Integer parseIntSafe(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        try {
            return Integer.parseInt(s.trim());
        } catch (NumberFormatException ex) {
            return null;
        }
    }

    private static String trimToNull(String s) {
        if (s == null) {
            return null;
        }
        String t = s.trim();
        return t.isEmpty() ? null : t;
    }

    private static String normalizeLower(String s) {
        return s == null ? "" : s.trim().toLowerCase(Locale.ROOT);
    }

    private static String firstNonBlank(String... candidates) {
        for (String c : candidates) {
            if (c != null && !c.isBlank()) {
                return c;
            }
        }
        return "";
    }

    private static String truncate(String s, int max) {
        return s.length() <= max ? s : s.substring(0, max - 3) + "...";
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }

    private static List<String> sortedCopy(List<String> list) {
        if (list == null || list.isEmpty()) {
            return List.of();
        }
        TreeSet<String> sorted = new TreeSet<>(list);
        return List.copyOf(sorted);
    }

    private static List<String> immutableCopy(List<String> list) {
        return (list == null || list.isEmpty()) ? List.of() : List.copyOf(list);
    }

    private static JsonArray toJsonStringArray(java.util.Collection<String> values) {
        JsonArray arr = new JsonArray();
        for (String v : values) {
            arr.add(v);
        }
        return arr;
    }

    private static JsonArray toJsonStringArrayCapped(List<String> values, int limit) {
        JsonArray arr = new JsonArray();
        int n = Math.min(limit, values.size());
        for (int i = 0; i < n; i++) {
            arr.add(values.get(i));
        }
        return arr;
    }

    private static JsonObject mapToJsonCounts(Map<String, Integer> map) {
        JsonObject o = new JsonObject();
        map.forEach(o::addProperty);
        return o;
    }

    // -------------------------------------------------------------------------
    // Data Records
    // -------------------------------------------------------------------------

    private record PatternRule(String pattern, int age) { }

    private record IndexedRule(int order, String pattern, int age) { }

    private record PatternIndex(
            List<PatternRule> allRules,
            Map<String, IndexedRule> literals,
            Map<String, IndexedRule[]> byNamespace,
            IndexedRule[] globals
    ) {
        static final PatternIndex EMPTY = new PatternIndex(List.of(), Map.of(), Map.of(), new IndexedRule[0]);

        IndexedRule match(String id) {
            IndexedRule best = literals.get(id);
            int bestOrder = best != null ? best.order() : Integer.MAX_VALUE;
            int colon = id.indexOf(':');
            IndexedRule[] nsRules = colon > 0 ? byNamespace.get(id.substring(0, colon)) : null;
            int ni = 0;
            int gi = 0;
            int nLen = nsRules != null ? nsRules.length : 0;
            int gLen = globals.length;
            while (ni < nLen || gi < gLen) {
                IndexedRule next;
                if (gi >= gLen || (ni < nLen && nsRules[ni].order() < globals[gi].order())) {
                    next = nsRules[ni++];
                } else {
                    next = globals[gi++];
                }
                if (next.order() >= bestOrder) {
                    break;
                }
                if (globMatches(id, next.pattern())) {
                    best = next;
                    bestOrder = next.order();
                    break;
                }
            }
            return best;
        }
    }

    private record RecipeActionRule(String action, Pattern pattern) { }

    public record AgeResolution(
            String target,
            int ageId,
            String ageKey,
            String ageName,
            String unlockQuestId,
            String rule,
            String matchedBy
    ) {
        static AgeResolution of(AgesSnapshot ages, String target, int ageId, String rule, String matchedBy) {
            AgeDef def = ages.byId().get(ageId);
            return new AgeResolution(
                    target,
                    ageId,
                    def != null ? def.key() : null,
                    def != null ? def.name() : null,
                    def != null ? def.unlockQuestId() : null,
                    rule,
                    matchedBy
            );
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("target", target);
            o.addProperty("ageId", ageId);
            if (ageKey != null) {
                o.addProperty("ageKey", ageKey);
            }
            if (ageName != null) {
                o.addProperty("ageName", ageName);
            }
            if (unlockQuestId != null) {
                o.addProperty("unlockQuestId", unlockQuestId);
            }
            o.addProperty("rule", rule);
            o.addProperty("matchedBy", matchedBy);
            return o;
        }
    }

    private record AgeDef(
            int id,
            String key,
            String name,
            String color,
            String unlockQuestId,
            List<String> gatedMods,
            List<String> gatedItems,
            List<String> gatedDimensions,
            List<String> gatedTags,
            List<String> gatedPatterns,
            List<String> gatedStructureIds,
            List<String> gatedStructureMods,
            List<String> gatedStructurePatterns
    ) { }

    private record AgesSnapshot(
            boolean present,
            String sourcePath,
            int version,
            int fallbackAge,
            boolean exemptCreative,
            List<String> exemptItems,
            Set<String> exemptIds,
            List<String> exemptGlobs,
            List<AgeDef> ages,
            Map<Integer, AgeDef> byId,
            Map<Integer, String> unlockQuestsByAge,
            Map<String, Integer> namespaces,
            Map<String, Integer> items,
            List<PatternRule> patterns,
            PatternIndex patternIndex,
            Map<String, Integer> tags,
            Map<String, Integer> dimensions,
            boolean structuresEnabled,
            boolean structuresBlockLocate,
            boolean structuresBlockEntry,
            boolean structuresBlockInteraction,
            int structureFallbackAge,
            Map<String, Integer> structureIds,
            List<PatternRule> structurePatterns,
            PatternIndex structurePatternIndex,
            Map<String, Integer> structureTags,
            Map<String, Integer> structureNamespaces
    ) {
        static AgesSnapshot empty(String sourcePath) {
            return new AgesSnapshot(false, sourcePath, 0, 1, true, List.of(), Set.of(), List.of(), List.of(),
                    Map.of(), Map.of(), Map.of(), Map.of(), List.of(), PatternIndex.EMPTY, Map.of(), Map.of(),
                    false, false, false, false, 1, Map.of(), List.of(), PatternIndex.EMPTY, Map.of(), Map.of());
        }
    }

    private record ChapterInfo(
            String id,
            String filename,
            String title,
            String subtitle,
            String group,
            int age,
            int orderIndex,
            int questCount,
            String source,
            String file
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("filename", filename);
            o.addProperty("title", title);
            if (!subtitle.isEmpty()) {
                o.addProperty("subtitle", subtitle);
            }
            if (!group.isEmpty()) {
                o.addProperty("group", group);
            }
            if (age > 0) {
                o.addProperty("age", age);
            }
            o.addProperty("questCount", questCount);
            o.addProperty("source", source);
            o.addProperty("file", file);
            return o;
        }
    }

    private record QuestEntry(
            String id,
            String chapterId,
            String chapterFile,
            String chapterTitle,
            String title,
            String subtitle,
            String description,
            String icon,
            int age,
            String source,
            List<String> dependencies,
            List<String> tasks,
            List<String> rewards
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("chapterId", chapterId);
            o.addProperty("chapterFile", chapterFile);
            o.addProperty("chapterTitle", chapterTitle);
            o.addProperty("title", title);
            if (!subtitle.isEmpty()) {
                o.addProperty("subtitle", subtitle);
            }
            if (!description.isEmpty()) {
                o.addProperty("description", truncate(description, 400));
            }
            if (!icon.isEmpty()) {
                o.addProperty("icon", icon);
            }
            if (age > 0) {
                o.addProperty("age", age);
            }
            o.addProperty("source", source);
            o.add("dependencies", toJsonStringArray(dependencies));
            o.add("tasks", toJsonStringArray(tasks));
            o.add("rewards", toJsonStringArray(rewards));
            return o;
        }
    }

    private record ScoredQuest(QuestEntry quest, int score) { }

    private record QuestsSnapshot(
            List<String> rootsFound,
            List<ChapterInfo> chapters,
            List<QuestEntry> quests,
            int langKeyCount,
            int parseErrors
    ) { }

    private record GuideDoc(
            String title,
            String modId,
            String book,
            String format,
            String locale,
            String source,
            String path,
            String text
    ) { }

    private record ScoredGuide(GuideDoc doc, int score) { }

    private record GuidesSnapshot(
            List<GuideDoc> docs,
            Map<String, Integer> sourceCounts,
            Map<String, Integer> formatCounts,
            int jarsScanned,
            int jarsWithGuides,
            boolean truncated
    ) { }

    private record KubeJsScript(
            String relativePath,
            String filename,
            String scope,
            long bytes,
            int lineCount,
            List<String> actions,
            List<String> lines
    ) {
        JsonObject toSummaryJson() {
            JsonObject o = new JsonObject();
            o.addProperty("path", relativePath);
            o.addProperty("filename", filename);
            o.addProperty("scope", scope);
            o.addProperty("bytes", bytes);
            o.addProperty("lineCount", lineCount);
            o.add("actions", toJsonStringArray(actions));
            return o;
        }
    }

    private record KubeJsSnapshot(
            boolean present,
            List<KubeJsScript> scripts,
            Map<String, Integer> scopeCounts
    ) { }
}
