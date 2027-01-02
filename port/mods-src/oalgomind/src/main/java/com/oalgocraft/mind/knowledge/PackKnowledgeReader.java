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
import java.util.Arrays;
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

    private static final Pattern AGE_TAG_PATTERN = Pattern.compile("^age_(\\d+)$", Pattern.CASE_INSENSITIVE);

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
        String qLower = query != null ? toLowerAsciiFast(query) : null;
        String chapterLower = chapterFilter != null ? toLowerAsciiFast(chapterFilter) : null;

        List<QuestEntry> allQuests = snapshot.quests();
        List<ScoredQuest> scored = new ArrayList<>(Math.min(limit * 2, 64));
        TrigramIndex trigIdx = (terms.length > 0 && allQuests.size() > 64) ? snapshot.trigramIndex() : null;
        int[] candidates = trigIdx != null ? trigIdx.narrowCandidates(terms) : null;

        if (candidates != null) {
            for (int c = 0; c < candidates.length; c++) {
                QuestEntry quest = allQuests.get(candidates[c]);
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
                int score = scoreQuest(quest, qLower, terms);
                if (score > 0) {
                    scored.add(new ScoredQuest(quest, score));
                }
            }
        } else {
            for (int i = 0, n = allQuests.size(); i < n; i++) {
                QuestEntry quest = allQuests.get(i);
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
                int score = terms.length == 0 ? sourceRankBoost(quest.source()) : scoreQuest(quest, qLower, terms);
                if (score > 0) {
                    scored.add(new ScoredQuest(quest, score));
                }
            }
        }

        scored.sort(Comparator.comparingInt(ScoredQuest::score).reversed()
                .thenComparingInt(s -> s.quest().age() > 0 ? s.quest().age() : 999)
                .thenComparing(s -> s.quest().chapterTitle())
                .thenComparing(s -> s.quest().title()));

        int returned = Math.min(limit, scored.size());
        JsonArray results = new JsonArray(returned);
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
            List<ChapterInfo> chapters = snapshot.chapters();
            JsonArray chapterSummaries = new JsonArray(chapters.size());
            for (int i = 0, n = chapters.size(); i < n; i++) {
                chapterSummaries.add(chapters.get(i).toJson());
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
        String qLower = query != null ? toLowerAsciiFast(query) : null;
        List<GuideDoc> allDocs = snapshot.docs();
        List<ScoredGuide> scored = new ArrayList<>(Math.min(limit * 2, 64));
        TrigramIndex trigIdx = (terms.length > 0 && allDocs.size() > 64) ? snapshot.trigramIndex() : null;
        int[] candidates = trigIdx != null ? trigIdx.narrowCandidates(terms) : null;

        if (candidates != null) {
            for (int c = 0; c < candidates.length; c++) {
                GuideDoc doc = allDocs.get(candidates[c]);
                if (!modFilter.isEmpty() && !doc.modIdLower().equals(modFilter)
                        && !doc.modIdLower().contains(modFilter)) {
                    continue;
                }
                if (!formatFilter.isEmpty() && !doc.format().equalsIgnoreCase(formatFilter)) {
                    continue;
                }
                int score = scoreGuide(doc, qLower, terms);
                if (score > 0) {
                    scored.add(new ScoredGuide(doc, score));
                }
            }
        } else {
            for (int i = 0, n = allDocs.size(); i < n; i++) {
                GuideDoc doc = allDocs.get(i);
                if (!modFilter.isEmpty() && !doc.modIdLower().equals(modFilter)
                        && !doc.modIdLower().contains(modFilter)) {
                    continue;
                }
                if (!formatFilter.isEmpty() && !doc.format().equalsIgnoreCase(formatFilter)) {
                    continue;
                }
                int score = terms.length == 0 ? 10 : scoreGuide(doc, qLower, terms);
                if (score > 0) {
                    scored.add(new ScoredGuide(doc, score));
                }
            }
        }

        scored.sort(Comparator.comparingInt(ScoredGuide::score).reversed()
                .thenComparing(s -> s.doc().modId())
                .thenComparing(s -> s.doc().title()));

        int returned = Math.min(limit, scored.size());
        JsonArray results = new JsonArray(returned);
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
            obj.addProperty("excerpt", buildExcerpt(doc.text(), doc.textLower(), terms, excerptChars));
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

        List<KubeJsScript> scripts = snapshot.scripts();
        JsonArray scriptsArr = new JsonArray(scripts.size());
        for (int i = 0, n = scripts.size(); i < n; i++) {
            KubeJsScript script = scripts.get(i);
            if (!scopeMatches(script.scope(), scopeParam)) {
                continue;
            }
            scriptsArr.add(script.toSummaryJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("present", snapshot.present());
        out.addProperty("scriptCount", scripts.size());
        out.add("scopeCounts", mapToJsonCounts(snapshot.scopeCounts()));
        out.add("scripts", scriptsArr);

        if (query != null || recipesOnly) {
            String effectiveScope = scopeParam.isEmpty() ? "recipes" : scopeParam;
            String[] terms = tokenize(query);
            JsonArray matches = new JsonArray(Math.min(limit, 32));
            int totalMatches = 0;

            for (int sIdx = 0, sn = scripts.size(); sIdx < sn; sIdx++) {
                KubeJsScript script = scripts.get(sIdx);
                if (!scopeMatches(script.scope(), effectiveScope)) {
                    continue;
                }
                List<String> lines = script.lines();
                String[] lineActions = script.lineActions();
                for (int i = 0, ln = lines.size(); i < ln; i++) {
                    String action = i < lineActions.length ? lineActions[i] : null;
                    if (recipesOnly && action == null) {
                        continue;
                    }
                    String line = lines.get(i);
                    if (terms.length > 0) {
                        if (!containsAllTermsIgnoreCase(line, terms)) {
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
                            immutableCopy(modsByAge.get(id)),
                            immutableCopy(itemsByAge.get(id)),
                            immutableCopy(dimsByAge.get(id)),
                            immutableCopy(tagsByAge.get(id)),
                            immutableCopy(patternsByAge.get(id)),
                            immutableCopy(structIdsByAge.get(id)),
                            immutableCopy(structModsByAge.get(id)),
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
        String q = toLowerAsciiFast(keyword);
        JsonArray matches = new JsonArray(Math.min(limit, 32));
        addAgeMapMatches(matches, ages, "namespace", ages.namespaces(), q, limit);
        addAgeMapMatches(matches, ages, "item", ages.items(), q, limit);
        addAgeMapMatches(matches, ages, "dimension", ages.dimensions(), q, limit);
        addAgeMapMatches(matches, ages, "tag", ages.tags(), q, limit);
        for (PatternRule pr : ages.patterns()) {
            if (matches.size() >= limit) {
                break;
            }
            // PatternRule.pattern() is already normalized to lowercase in readPatternIndex().
            if (pr.pattern().contains(q)) {
                matches.add(ageMatchObj("pattern", pr.pattern(), pr.age(), ages));
            }
        }
        addAgeMapMatches(matches, ages, "structure_id", ages.structureIds(), q, limit);
        addAgeMapMatches(matches, ages, "structure_namespace", ages.structureNamespaces(), q, limit);
        for (PatternRule pr : ages.structurePatterns()) {
            if (matches.size() >= limit) {
                break;
            }
            if (pr.pattern().contains(q)) {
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
            // Keys from readIntMap() are already normalized to lowercase.
            if (e.getKey().contains(q)) {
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

                    quests.add(QuestEntry.of(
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
        quests.add(QuestEntry.of(id, chapterId, chapterFile, chapterTitle, title, subtitle, desc, icon,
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
        return q.chapterIdLower().equals(chapterLower)
                || q.chapterFileLower().contains(chapterLower)
                || q.chapterTitleLower().contains(chapterLower);
    }

    private static boolean questContainsTerm(QuestEntry q, String term) {
        return q.titleLower().contains(term)
                || q.tasksLower().contains(term)
                || q.descLower().contains(term)
                || q.chapterCombinedLower().contains(term)
                || q.rewardsLower().contains(term)
                || q.subLower().contains(term)
                || q.iconLower().contains(term)
                || q.idLower().contains(term);
    }

    private static int scoreQuest(QuestEntry q, String qLower, String[] terms) {
        for (int i = 0; i < terms.length; i++) {
            if (!questContainsTerm(q, terms[i])) {
                return 0;
            }
        }
        String idLower = q.idLower();
        String titleLower = q.titleLower();
        String subLower = q.subLower();
        String chLower = q.chapterCombinedLower();
        String descLower = q.descLower();
        String iconLower = q.iconLower();
        String tasksLower = q.tasksLower();
        String rewardsLower = q.rewardsLower();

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
        for (int i = 0; i < terms.length; i++) {
            String t = terms[i];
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
                    GuideDoc doc = GuideDoc.of(title, "oalgocraft", "documentation", "markdown",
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
                    List<MatchedZipGuide> matchedEntries = new ArrayList<>();
                    Set<String> modonomiconMods = new HashSet<>();
                    Set<String> englishBases = null;
                    Enumeration<? extends ZipEntry> entries = zf.entries();
                    while (entries.hasMoreElements()) {
                        ZipEntry ze = entries.nextElement();
                        if (ze.isDirectory()) {
                            continue;
                        }
                        String name = ze.getName();
                        if (name.contains("/patchouli_books/") && name.endsWith(".json")) {
                            Matcher mp = PATCHOULI_JAR_PATH.matcher(name);
                            if (mp.matches()) {
                                String loc = detectLocale(name);
                                matchedEntries.add(new MatchedZipGuide(ze, name, "patchouli", mp.group(1), mp.group(2), loc));
                                if ("en_us".equals(loc)) {
                                    if (englishBases == null) englishBases = new HashSet<>();
                                    englishBases.add(name.replace("/en_us/", "/<LOC>/"));
                                }
                            }
                        } else if (name.contains("/guideme_guides/") && name.endsWith(".md")) {
                            Matcher mg = GUIDEME_JAR_PATH.matcher(name);
                            if (mg.matches()) {
                                String loc = detectLocale(name);
                                matchedEntries.add(new MatchedZipGuide(ze, name, "guideme", mg.group(1), mg.group(2), loc));
                                if ("en_us".equals(loc)) {
                                    if (englishBases == null) englishBases = new HashSet<>();
                                    englishBases.add(name.replace("/en_us/", "/<LOC>/"));
                                }
                            }
                        } else if (name.contains("/modonomicon/") && !name.contains("/font/") && name.endsWith(".json")) {
                            Matcher mm = MODONOMICON_JAR_PATH.matcher(name);
                            if (mm.matches()) {
                                String modId = mm.group(1);
                                String book = mm.group(2) != null ? mm.group(2) : "default";
                                String loc = detectLocale(name);
                                matchedEntries.add(new MatchedZipGuide(ze, name, "modonomicon", modId, book, loc));
                                modonomiconMods.add(modId);
                                if ("en_us".equals(loc)) {
                                    if (englishBases == null) englishBases = new HashSet<>();
                                    englishBases.add(name.replace("/en_us/", "/<LOC>/"));
                                }
                            }
                        }
                    }

                    if (matchedEntries.isEmpty()) {
                        continue;
                    }
                    jarsWithGuides++;

                    Map<String, Map<String, String>> modLangs = modonomiconMods.isEmpty()
                            ? Map.of()
                            : HashMap.newHashMap(modonomiconMods.size());
                    for (String modId : modonomiconMods) {
                        Map<String, String> lang = loadZipLang(zf, "assets/" + modId + "/lang/en_us.json");
                        if (!lang.isEmpty()) {
                            modLangs.put(modId, lang);
                        }
                    }

                    for (int i = 0, n = matchedEntries.size(); i < n; i++) {
                        if (docs.size() >= MAX_GUIDE_DOCS) {
                            truncated[0] = true;
                            break;
                        }
                        MatchedZipGuide mg = matchedEntries.get(i);
                        String locale = mg.locale();
                        if (englishBases != null && !"en_us".equals(locale) && !"neutral".equals(locale)) {
                            String normalized = mg.name().replace("/" + locale + "/", "/<LOC>/");
                            if (englishBases.contains(normalized)) {
                                continue;
                            }
                        }
                        try {
                            String raw = readZipUtf8Bounded(zf, mg.entry(), MAX_TEXT_FILE_BYTES);
                            String fullPath = jarName + "!" + mg.name();
                            switch (mg.format()) {
                                case "patchouli" -> {
                                    GuideDoc doc = parsePatchouliJson(mg.modId(), mg.book(),
                                            fullPath, locale, "mod_jar", raw);
                                    if (doc != null) {
                                        addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                    }
                                }
                                case "guideme" -> {
                                    String fallbackTitle = stripExtension(lastSegment(mg.name()));
                                    String title = extractMarkdownTitle(raw, fallbackTitle);
                                    GuideDoc doc = GuideDoc.of(title, mg.modId(), mg.book(), "guideme",
                                            locale, "mod_jar", fullPath, boundText(cleanMarkdown(raw)));
                                    addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                }
                                case "modonomicon" -> {
                                    Map<String, String> lang = modLangs.getOrDefault(mg.modId(), Map.of());
                                    GuideDoc doc = parseModonomiconJson(mg.modId(), mg.book(),
                                            fullPath, locale, raw, lang);
                                    if (doc != null) {
                                        addGuideDoc(docs, sourceCounts, formatCounts, doc);
                                    }
                                }
                                default -> { }
                            }
                        } catch (Exception ex) {
                            LOG.debug("Failed reading guide entry {} in {}: {}", mg.name(), jarName, ex.getMessage());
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
        return GuideDoc.of(cleanGuideFormatting(title), modId, book, "patchouli", locale, source, path,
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
        return GuideDoc.of(cleanGuideFormatting(title), modId, book, "modonomicon", locale, "mod_jar", path,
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
            Map<String, String> out = HashMap.newHashMap(obj.size());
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

    private static int scoreGuide(GuideDoc doc, String qLower, String[] terms) {
        String titleLower = doc.titleLower();
        String textLower = doc.textLower();
        String metaLower = doc.metaLower();
        for (int i = 0; i < terms.length; i++) {
            String t = terms[i];
            if (!titleLower.contains(t) && !textLower.contains(t) && !metaLower.contains(t)) {
                return 0;
            }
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
        for (int i = 0; i < terms.length; i++) {
            String t = terms[i];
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

    private static String buildExcerpt(String text, String textLower, String[] terms, int maxChars) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (text.length() <= maxChars) {
            return text;
        }
        int hit = -1;
        for (int i = 0; i < terms.length; i++) {
            int idx = textLower.indexOf(terms[i]);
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
        StringBuilder sb = new StringBuilder((end - start) + 6);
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
                int lineCount = lines.size();
                String[] lineActions = new String[lineCount];
                Set<String> actions = new LinkedHashSet<>();
                for (int i = 0; i < lineCount; i++) {
                    String action = detectRecipeAction(lines.get(i));
                    if (action != null) {
                        lineActions[i] = action;
                        actions.add(action);
                    }
                }
                scripts.add(new KubeJsScript(rel, p.getFileName().toString(), scope, bytes, lineCount,
                        List.copyOf(actions), lines, lineActions));
            } catch (Exception ex) {
                LOG.debug("Failed reading KubeJS script {}: {}", p, ex.getMessage());
                scripts.add(new KubeJsScript(rel, p.getFileName().toString(), scope, 0L, 0,
                        List.of(), List.of(), EMPTY_STRING_ARRAY));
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
        if (line == null || line.isEmpty()) {
            return null;
        }
        int len = line.length();
        int start = 0;
        while (start < len && line.charAt(start) <= ' ') {
            start++;
        }
        if (start >= len) {
            return null;
        }
        char c0 = line.charAt(start);
        if (c0 == '*' || (c0 == '/' && start + 1 < len && (line.charAt(start + 1) == '/' || line.charAt(start + 1) == '*'))) {
            return null;
        }
        // Fast structural pre-filter: every non-JEI rule requires '.' or '('; skip pure braces/assignments quickly.
        boolean hasDot = line.indexOf('.', start) >= 0;
        if (!hasDot && !containsIgnoreCaseAscii(line, "jei")
                && !line.contains("hideItems") && !line.contains("addItems")) {
            return null;
        }
        String trimmed = start == 0 ? line : line.substring(start);
        for (int i = 0, n = RECIPE_ACTION_RULES.size(); i < n; i++) {
            RecipeActionRule rule = RECIPE_ACTION_RULES.get(i);
            if (!hasDot && !"jei".equals(rule.action())) {
                continue;
            }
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
            int start = i;
            // Fast path: scan for closing quote without allocating a StringBuilder when no escapes appear.
            while (i < n) {
                char c = s.charAt(i);
                if (c == quote) {
                    String result = s.substring(start, i);
                    i++;
                    return result;
                }
                if (c == '\\') {
                    break;
                }
                i++;
            }
            if (i >= n) {
                return s.substring(start, n);
            }
            StringBuilder sb = new StringBuilder(Math.max(16, (i - start) + 16));
            if (i > start) {
                sb.append(s, start, i);
            }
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
                                try {
                                    sb.append((char) Integer.parseInt(s, i, i + 4, 16));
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
            int end = i;
            while (end > start && s.charAt(end - 1) <= ' ') {
                end--;
            }
            while (start < end && s.charAt(start) <= ' ') {
                start++;
            }
            int len = end - start;
            if (len == 0) {
                return JsonNull.INSTANCE;
            }
            char first = s.charAt(start);
            if ((first >= '0' && first <= '9') || first == '-' || first == '+' || first == '.') {
                return parseNumberOrBareSlice(s, start, end);
            }
            if (len == 4) {
                if (s.regionMatches(start, "true", 0, 4) || s.regionMatches(start, "TRUE", 0, 4)) {
                    return JSON_TRUE;
                }
                if (s.regionMatches(start, "null", 0, 4) || s.regionMatches(start, "NULL", 0, 4)) {
                    return JsonNull.INSTANCE;
                }
            } else if (len == 5) {
                if (s.regionMatches(start, "false", 0, 5) || s.regionMatches(start, "FALSE", 0, 5)) {
                    return JSON_FALSE;
                }
            }
            String token = s.substring(start, end);
            return switch (token) {
                case "NaN" -> new JsonPrimitive(Double.NaN);
                case "Infinity", "+Infinity" -> new JsonPrimitive(Double.POSITIVE_INFINITY);
                case "-Infinity" -> new JsonPrimitive(Double.NEGATIVE_INFINITY);
                default -> new JsonPrimitive(token);
            };
        }

        private static final JsonPrimitive JSON_TRUE = new JsonPrimitive(Boolean.TRUE);
        private static final JsonPrimitive JSON_FALSE = new JsonPrimitive(Boolean.FALSE);

        private static JsonElement parseNumberOrBareSlice(String s, int start, int end) {
            int len = end - start;
            // Handle 0x / -0x hex literals
            if (len >= 3) {
                int p = s.charAt(start) == '-' ? start + 1 : start;
                if (p + 2 < end && s.charAt(p) == '0' && (s.charAt(p + 1) == 'x' || s.charAt(p + 1) == 'X')) {
                    String token = s.substring(start, end);
                    try {
                        return new JsonPrimitive(Long.decode(token));
                    } catch (NumberFormatException ignored) {
                        return new JsonPrimitive(token);
                    }
                }
            }
            char last = s.charAt(end - 1);
            boolean hasIntSuffix = last == 'L' || last == 'l' || last == 'b' || last == 'B'
                    || last == 's' || last == 'S';
            boolean hasFloatSuffix = last == 'd' || last == 'D' || last == 'f' || last == 'F';
            int numEnd = ((hasIntSuffix || hasFloatSuffix) && len > 1) ? end - 1 : end;
            if (numEnd > start) {
                boolean isFloat = hasFloatSuffix;
                if (!isFloat) {
                    for (int k = start; k < numEnd; k++) {
                        char ch = s.charAt(k);
                        if (ch == '.' || ch == 'e' || ch == 'E') {
                            isFloat = true;
                            break;
                        }
                    }
                }
                try {
                    if (!isFloat) {
                        return new JsonPrimitive(Long.parseLong(s, start, numEnd, 10));
                    }
                    return new JsonPrimitive(Double.parseDouble(s.substring(start, numEnd)));
                } catch (NumberFormatException ignored) {
                    // Fall through to bare string
                }
            }
            String token = s.substring(start, end);
            if ("-Infinity".equals(token)) {
                return new JsonPrimitive(Double.NEGATIVE_INFINITY);
            }
            if ("+Infinity".equals(token)) {
                return new JsonPrimitive(Double.POSITIVE_INFINITY);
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
        long fileSize = -1L;
        try {
            fileSize = Files.size(path);
        } catch (IOException ignored) {
            // Fall back to streaming read.
        }
        try (InputStream in = Files.newInputStream(path)) {
            return readStreamUtf8Bounded(in, maxBytes, fileSize);
        }
    }

    private static String readZipUtf8Bounded(ZipFile zf, ZipEntry ze, int maxBytes) throws IOException {
        long entrySize = ze.getSize();
        try (InputStream in = zf.getInputStream(ze)) {
            return readStreamUtf8Bounded(in, maxBytes, entrySize);
        }
    }

    static String readStreamUtf8Bounded(InputStream in, int maxBytes, long sizeHint) throws IOException {
        if (sizeHint == 0L || maxBytes <= 0) {
            return "";
        }
        if (sizeHint > 0L && sizeHint <= maxBytes) {
            int expected = (int) sizeHint;
            byte[] direct = new byte[expected];
            int off = 0;
            int read;
            while (off < expected && (read = in.read(direct, off, expected - off)) != -1) {
                off += read;
            }
            if (off < expected || expected == maxBytes) {
                return new String(direct, 0, off, StandardCharsets.UTF_8);
            }
            int extra = in.read();
            if (extra == -1) {
                return new String(direct, 0, off, StandardCharsets.UTF_8);
            }
            // Stream larger than sizeHint: preserve the extra byte and spill into bounded ByteArrayOutputStream.
            ByteArrayOutputStream out = new ByteArrayOutputStream(Math.min(maxBytes, expected + 8192));
            out.write(direct, 0, off);
            out.write(extra);
            byte[] buf = new byte[8192];
            int remaining = maxBytes - off - 1;
            while (remaining > 0 && (read = in.read(buf, 0, Math.min(buf.length, remaining))) != -1) {
                out.write(buf, 0, read);
                remaining -= read;
            }
            return out.toString(StandardCharsets.UTF_8);
        }
        int initCap = (sizeHint > 0L) ? Math.min(maxBytes, (int) Math.min(sizeHint, 65_536L)) : 4096;
        ByteArrayOutputStream out = new ByteArrayOutputStream(initCap);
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
        if (raw == null || raw.isEmpty()) {
            return fallback;
        }
        int len = raw.length();
        int pos = 0;
        while (pos < len) {
            int nl = raw.indexOf('\n', pos);
            int lineEnd = nl >= 0 ? nl : len;
            int s = pos;
            while (s < lineEnd && raw.charAt(s) <= ' ') {
                s++;
            }
            if (s < lineEnd && raw.charAt(s) == '#') {
                while (s < lineEnd && raw.charAt(s) == '#') {
                    s++;
                }
                while (s < lineEnd && raw.charAt(s) <= ' ') {
                    s++;
                }
                int e = lineEnd;
                while (e > s && raw.charAt(e - 1) <= ' ') {
                    e--;
                }
                if (e > s) {
                    return raw.substring(s, e);
                }
            }
            pos = nl >= 0 ? nl + 1 : len;
        }
        return fallback;
    }

    private static String cleanMarkdown(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int start = 0;
        if (raw.startsWith("---")) {
            int endFm = raw.indexOf("\n---", 3);
            if (endFm > 0) {
                start = endFm + 4;
            }
        }
        int len = raw.length();
        StringBuilder sb = new StringBuilder(Math.min(len - start, MAX_GUIDE_TEXT_CHARS));
        boolean prevSpace = true;
        int i = start;
        while (i < len) {
            char c = raw.charAt(i);
            if (c == '[') {
                int closeBracket = raw.indexOf(']', i + 1);
                if (closeBracket > i + 1 && closeBracket + 1 < len && raw.charAt(closeBracket + 1) == '(') {
                    int closeParen = raw.indexOf(')', closeBracket + 2);
                    if (closeParen > closeBracket + 1) {
                        for (int k = i + 1; k < closeBracket; k++) {
                            char lc = raw.charAt(k);
                            if (Character.isWhitespace(lc) || lc == '`' || lc == '#' || lc == '*' || lc == '_' || lc == '>') {
                                if (!prevSpace) {
                                    sb.append(' ');
                                    prevSpace = true;
                                }
                            } else {
                                sb.append(lc);
                                prevSpace = false;
                            }
                        }
                        i = closeParen + 1;
                        continue;
                    }
                }
            }
            if (Character.isWhitespace(c) || c == '`' || c == '#' || c == '*' || c == '_' || c == '>') {
                if (!prevSpace) {
                    sb.append(' ');
                    prevSpace = true;
                }
            } else {
                sb.append(c);
                prevSpace = false;
            }
            i++;
        }
        int outLen = sb.length();
        if (outLen > 0 && sb.charAt(outLen - 1) == ' ') {
            sb.setLength(outLen - 1);
        }
        return sb.toString();
    }

    private static String cleanGuideFormatting(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        StringBuilder sb = new StringBuilder(Math.min(len, MAX_GUIDE_TEXT_CHARS));
        boolean prevSpace = true;
        int i = 0;
        while (i < len) {
            char c = raw.charAt(i);
            // Patchouli format codes: $(...) -> space
            if (c == '$' && i + 1 < len && raw.charAt(i + 1) == '(') {
                int close = raw.indexOf(')', i + 2);
                if (close > i + 1) {
                    if (!prevSpace) {
                        sb.append(' ');
                        prevSpace = true;
                    }
                    i = close + 1;
                    continue;
                }
            }
            // Modonomicon color code [#](...) -> empty, or Markdown link [label](url) -> label
            if (c == '[') {
                if (i + 3 < len && raw.charAt(i + 1) == '#' && raw.charAt(i + 2) == ']' && raw.charAt(i + 3) == '(') {
                    int close = raw.indexOf(')', i + 4);
                    if (close > i + 3) {
                        i = close + 1;
                        continue;
                    }
                }
                int closeBracket = raw.indexOf(']', i + 1);
                if (closeBracket > i + 1 && closeBracket + 1 < len && raw.charAt(closeBracket + 1) == '(') {
                    int closeParen = raw.indexOf(')', closeBracket + 2);
                    if (closeParen > closeBracket + 1) {
                        for (int k = i + 1; k < closeBracket; k++) {
                            char lc = raw.charAt(k);
                            if (Character.isWhitespace(lc)) {
                                if (!prevSpace) {
                                    sb.append(' ');
                                    prevSpace = true;
                                }
                            } else {
                                sb.append(lc);
                                prevSpace = false;
                            }
                        }
                        i = closeParen + 1;
                        continue;
                    }
                }
            }
            // Literal \n -> space
            if (c == '\\' && i + 1 < len && raw.charAt(i + 1) == 'n') {
                if (!prevSpace) {
                    sb.append(' ');
                    prevSpace = true;
                }
                i += 2;
                continue;
            }
            // Strip ** and __
            if ((c == '*' && i + 1 < len && raw.charAt(i + 1) == '*')
                    || (c == '_' && i + 1 < len && raw.charAt(i + 1) == '_')) {
                i += 2;
                continue;
            }
            if (Character.isWhitespace(c)) {
                if (!prevSpace) {
                    sb.append(' ');
                    prevSpace = true;
                }
            } else {
                sb.append(c);
                prevSpace = false;
            }
            i++;
        }
        int outLen = sb.length();
        if (outLen > 0 && sb.charAt(outLen - 1) == ' ') {
            sb.setLength(outLen - 1);
        }
        return sb.toString();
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

    private static final String[] EMPTY_STRING_ARRAY = new String[0];

    private static String toLowerAsciiFast(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        for (int i = 0, n = s.length(); i < n; i++) {
            char c = s.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                return s.toLowerCase(Locale.ROOT);
            }
        }
        return s;
    }

    private static String[] tokenize(String query) {
        if (query == null || query.isEmpty()) {
            return EMPTY_STRING_ARRAY;
        }
        String norm = toLowerAsciiFast(query.trim());
        if (norm.isEmpty()) {
            return EMPTY_STRING_ARRAY;
        }
        int len = norm.length();
        int count = 0;
        int i = 0;
        while (i < len) {
            while (i < len && Character.isWhitespace(norm.charAt(i))) i++;
            if (i < len) {
                count++;
                while (i < len && !Character.isWhitespace(norm.charAt(i))) i++;
            }
        }
        if (count == 0) {
            return EMPTY_STRING_ARRAY;
        }
        if (count == 1) {
            return new String[]{norm};
        }
        String[] out = new String[count];
        int idx = 0;
        i = 0;
        while (i < len) {
            while (i < len && Character.isWhitespace(norm.charAt(i))) i++;
            int start = i;
            while (i < len && !Character.isWhitespace(norm.charAt(i))) i++;
            if (i > start) {
                out[idx++] = norm.substring(start, i);
            }
        }
        return out;
    }

    private static boolean containsAllTermsIgnoreCase(String haystack, String[] terms) {
        for (int i = 0; i < terms.length; i++) {
            if (!containsIgnoreCaseAscii(haystack, terms[i])) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsIgnoreCaseAscii(String haystack, String needleLower) {
        int nLen = needleLower.length();
        if (nLen == 0) {
            return true;
        }
        if (haystack == null || haystack.length() < nLen) {
            return false;
        }
        int max = haystack.length() - nLen;
        char first = needleLower.charAt(0);
        for (int i = 0; i <= max; i++) {
            char c = haystack.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                c = (char) (c + 32);
            }
            if (c == first) {
                int j = 1;
                while (j < nLen) {
                    char hc = haystack.charAt(i + j);
                    if (hc >= 'A' && hc <= 'Z') {
                        hc = (char) (hc + 32);
                    }
                    if (hc != needleLower.charAt(j)) {
                        break;
                    }
                    j++;
                }
                if (j == nLen) {
                    return true;
                }
            }
        }
        return false;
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

    private static List<String> immutableCopy(List<String> list) {
        return (list == null || list.isEmpty()) ? List.of() : List.copyOf(list);
    }

    private static JsonArray toJsonStringArray(java.util.Collection<String> values) {
        JsonArray arr = new JsonArray(values.size());
        for (String v : values) {
            arr.add(v);
        }
        return arr;
    }

    private static JsonArray toJsonStringArrayCapped(List<String> values, int limit) {
        int n = Math.min(limit, values.size());
        JsonArray arr = new JsonArray(n);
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

    private record MatchedZipGuide(
            ZipEntry entry,
            String name,
            String format,
            String modId,
            String book,
            String locale
    ) { }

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
            List<String> rewards,
            String idLower,
            String chapterIdLower,
            String chapterFileLower,
            String chapterTitleLower,
            String chapterCombinedLower,
            String titleLower,
            String subLower,
            String descLower,
            String iconLower,
            String tasksLower,
            String rewardsLower
    ) {
        static QuestEntry of(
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
            String chTitleLower = toLowerAsciiFast(chapterTitle);
            String chFileLower = toLowerAsciiFast(chapterFile);
            String chCombined = chTitleLower.isEmpty() ? chFileLower
                    : (chFileLower.isEmpty() ? chTitleLower : chTitleLower + " " + chFileLower);
            String tasksLower = tasks.isEmpty() ? "" : toLowerAsciiFast(String.join(" ", tasks));
            String rewardsLower = rewards.isEmpty() ? "" : toLowerAsciiFast(String.join(" ", rewards));
            return new QuestEntry(
                    id, chapterId, chapterFile, chapterTitle, title, subtitle, description, icon,
                    age, source, dependencies, tasks, rewards,
                    toLowerAsciiFast(id),
                    toLowerAsciiFast(chapterId),
                    chFileLower,
                    chTitleLower,
                    chCombined,
                    toLowerAsciiFast(title),
                    toLowerAsciiFast(subtitle),
                    toLowerAsciiFast(description),
                    toLowerAsciiFast(icon),
                    tasksLower,
                    rewardsLower
            );
        }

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

    private static final class QuestsSnapshot {
        private final List<String> rootsFound;
        private final List<ChapterInfo> chapters;
        private final List<QuestEntry> quests;
        private final int langKeyCount;
        private final int parseErrors;
        private volatile TrigramIndex trigramIndex;

        QuestsSnapshot(
                List<String> rootsFound,
                List<ChapterInfo> chapters,
                List<QuestEntry> quests,
                int langKeyCount,
                int parseErrors
        ) {
            this.rootsFound = rootsFound;
            this.chapters = chapters;
            this.quests = quests;
            this.langKeyCount = langKeyCount;
            this.parseErrors = parseErrors;
        }

        List<String> rootsFound() { return rootsFound; }
        List<ChapterInfo> chapters() { return chapters; }
        List<QuestEntry> quests() { return quests; }
        int langKeyCount() { return langKeyCount; }
        int parseErrors() { return parseErrors; }

        TrigramIndex trigramIndex() {
            TrigramIndex idx = trigramIndex;
            if (idx != null) return idx;
            synchronized (this) {
                idx = trigramIndex;
                if (idx == null) {
                    idx = TrigramIndex.buildForQuests(quests);
                    trigramIndex = idx;
                }
                return idx;
            }
        }
    }

    private record GuideDoc(
            String title,
            String modId,
            String book,
            String format,
            String locale,
            String source,
            String path,
            String text,
            String titleLower,
            String modIdLower,
            String metaLower,
            String textLower
    ) {
        static GuideDoc of(
                String title,
                String modId,
                String book,
                String format,
                String locale,
                String source,
                String path,
                String text
        ) {
            String modLower = toLowerAsciiFast(modId);
            String metaLower = modLower + " " + toLowerAsciiFast(book) + " " + toLowerAsciiFast(path);
            return new GuideDoc(
                    title, modId, book, format, locale, source, path, text,
                    toLowerAsciiFast(title),
                    modLower,
                    metaLower,
                    toLowerAsciiFast(text)
            );
        }
    }

    private record ScoredGuide(GuideDoc doc, int score) { }

    private static final class GuidesSnapshot {
        private final List<GuideDoc> docs;
        private final Map<String, Integer> sourceCounts;
        private final Map<String, Integer> formatCounts;
        private final int jarsScanned;
        private final int jarsWithGuides;
        private final boolean truncated;
        private volatile TrigramIndex trigramIndex;

        GuidesSnapshot(
                List<GuideDoc> docs,
                Map<String, Integer> sourceCounts,
                Map<String, Integer> formatCounts,
                int jarsScanned,
                int jarsWithGuides,
                boolean truncated
        ) {
            this.docs = docs;
            this.sourceCounts = sourceCounts;
            this.formatCounts = formatCounts;
            this.jarsScanned = jarsScanned;
            this.jarsWithGuides = jarsWithGuides;
            this.truncated = truncated;
        }

        List<GuideDoc> docs() { return docs; }
        Map<String, Integer> sourceCounts() { return sourceCounts; }
        Map<String, Integer> formatCounts() { return formatCounts; }
        int jarsScanned() { return jarsScanned; }
        int jarsWithGuides() { return jarsWithGuides; }
        boolean truncated() { return truncated; }

        TrigramIndex trigramIndex() {
            TrigramIndex idx = trigramIndex;
            if (idx != null) return idx;
            synchronized (this) {
                idx = trigramIndex;
                if (idx == null) {
                    idx = TrigramIndex.buildForGuides(docs);
                    trigramIndex = idx;
                }
                return idx;
            }
        }
    }

    /**
     * Lazy CSR 3-gram ASCII inverted index for {@link QuestsSnapshot} and {@link GuidesSnapshot}.
     * Guarantees zero false negatives: any document containing an ASCII search term of length >= 3
     * is guaranteed to appear in the posting slice of every 3-gram of that term.
     */
    private static final class TrigramIndex {
        private static final int[] EMPTY_INT = new int[0];

        private final int docCount;
        private final int[] keys;
        private final int[] offsets;
        private final int[] counts;
        private final int mask;
        private final int[] postings;

        private TrigramIndex(int docCount, int[] keys, int[] offsets, int[] counts, int mask, int[] postings) {
            this.docCount = docCount;
            this.keys = keys;
            this.offsets = offsets;
            this.counts = counts;
            this.mask = mask;
            this.postings = postings;
        }

        static TrigramIndex buildForQuests(List<QuestEntry> quests) {
            int n = quests.size();
            Builder b = new Builder(n, Math.min(n * 16, 32768));
            for (int i = 0; i < n; i++) {
                QuestEntry q = quests.get(i);
                b.countField(q.idLower(), i);
                b.countField(q.titleLower(), i);
                b.countField(q.subLower(), i);
                b.countField(q.chapterCombinedLower(), i);
                b.countField(q.descLower(), i);
                b.countField(q.iconLower(), i);
                b.countField(q.tasksLower(), i);
                b.countField(q.rewardsLower(), i);
            }
            b.preparePass2();
            for (int i = 0; i < n; i++) {
                QuestEntry q = quests.get(i);
                b.fillField(q.idLower(), i);
                b.fillField(q.titleLower(), i);
                b.fillField(q.subLower(), i);
                b.fillField(q.chapterCombinedLower(), i);
                b.fillField(q.descLower(), i);
                b.fillField(q.iconLower(), i);
                b.fillField(q.tasksLower(), i);
                b.fillField(q.rewardsLower(), i);
            }
            return b.freeze();
        }

        static TrigramIndex buildForGuides(List<GuideDoc> docs) {
            int n = docs.size();
            Builder b = new Builder(n, Math.min(n * 32, 65536));
            for (int i = 0; i < n; i++) {
                GuideDoc d = docs.get(i);
                b.countField(d.titleLower(), i);
                b.countField(d.metaLower(), i);
                b.countField(d.textLower(), i);
            }
            b.preparePass2();
            for (int i = 0; i < n; i++) {
                GuideDoc d = docs.get(i);
                b.fillField(d.titleLower(), i);
                b.fillField(d.metaLower(), i);
                b.fillField(d.textLower(), i);
            }
            return b.freeze();
        }

        /**
         * Returns a narrowed candidate document ID array for {@code terms}, an empty array if
         * definitely zero documents can match, or {@code null} if full scan is cheaper/required.
         */
        int[] narrowCandidates(String[] terms) {
            int bestSlot = -1;
            int bestCount = Integer.MAX_VALUE;
            for (int i = 0; i < terms.length; i++) {
                String tok = terms[i];
                int tLen = tok.length();
                if (tLen < 3 || !isPureAscii(tok)) {
                    continue;
                }
                for (int p = 0; p <= tLen - 3; p++) {
                    int key = encodeTrigram(tok, p);
                    if (key == 0) continue;
                    int slot = findSlot(key);
                    if (slot < 0) {
                        return EMPTY_INT;
                    }
                    int c = counts[slot];
                    if (c < bestCount) {
                        bestCount = c;
                        bestSlot = slot;
                    }
                }
            }
            if (bestSlot < 0 || bestCount >= (docCount >>> 1)) {
                return null;
            }
            int off = offsets[bestSlot];
            return Arrays.copyOfRange(postings, off, off + bestCount);
        }

        private int findSlot(int key) {
            int slot = mixHash(key) & mask;
            while (true) {
                int k = keys[slot];
                if (k == 0) return -1;
                if (k == key) return slot;
                slot = (slot + 1) & mask;
            }
        }

        private static final class Builder {
            final int docCount;
            int[] keys;
            int[] counts;
            int[] lastDoc;
            int mask;
            int distinct;
            int threshold;
            int totalPostings;
            int[] offsets;
            int[] cursor;
            int[] postings;

            Builder(int docCount, int expectedTrigrams) {
                this.docCount = docCount;
                int cap = tableSizeFor(expectedTrigrams);
                this.keys = new int[cap];
                this.counts = new int[cap];
                this.lastDoc = new int[cap];
                Arrays.fill(this.lastDoc, -1);
                this.mask = cap - 1;
                this.threshold = (cap * 2) / 3;
            }

            void countField(String s, int doc) {
                if (s == null) return;
                int len = s.length();
                if (len < 3) return;
                for (int p = 0; p <= len - 3; p++) {
                    int key = encodeTrigram(s, p);
                    if (key == 0) continue;
                    int slot = mixHash(key) & mask;
                    while (true) {
                        int k = keys[slot];
                        if (k == 0) {
                            keys[slot] = key;
                            counts[slot] = 1;
                            lastDoc[slot] = doc;
                            totalPostings++;
                            if (++distinct >= threshold) {
                                rehash();
                            }
                            break;
                        }
                        if (k == key) {
                            if (lastDoc[slot] != doc) {
                                lastDoc[slot] = doc;
                                counts[slot]++;
                                totalPostings++;
                            }
                            break;
                        }
                        slot = (slot + 1) & mask;
                    }
                }
            }

            private void rehash() {
                int newCap = keys.length << 1;
                int newMask = newCap - 1;
                int[] nk = new int[newCap];
                int[] nc = new int[newCap];
                int[] nl = new int[newCap];
                Arrays.fill(nl, -1);
                for (int i = 0; i < keys.length; i++) {
                    int ok = keys[i];
                    if (ok != 0) {
                        int slot = mixHash(ok) & newMask;
                        while (nk[slot] != 0) slot = (slot + 1) & newMask;
                        nk[slot] = ok;
                        nc[slot] = counts[i];
                        nl[slot] = lastDoc[i];
                    }
                }
                keys = nk;
                counts = nc;
                lastDoc = nl;
                mask = newMask;
                threshold = (newCap * 2) / 3;
            }

            void preparePass2() {
                offsets = new int[keys.length];
                cursor = new int[keys.length];
                int running = 0;
                for (int i = 0; i < keys.length; i++) {
                    if (keys[i] != 0) {
                        offsets[i] = running;
                        cursor[i] = running;
                        running += counts[i];
                    }
                }
                postings = new int[totalPostings];
                Arrays.fill(lastDoc, -1);
            }

            void fillField(String s, int doc) {
                if (s == null) return;
                int len = s.length();
                if (len < 3) return;
                for (int p = 0; p <= len - 3; p++) {
                    int key = encodeTrigram(s, p);
                    if (key == 0) continue;
                    int slot = mixHash(key) & mask;
                    while (keys[slot] != key) {
                        slot = (slot + 1) & mask;
                    }
                    if (lastDoc[slot] != doc) {
                        lastDoc[slot] = doc;
                        postings[cursor[slot]++] = doc;
                    }
                }
            }

            TrigramIndex freeze() {
                return new TrigramIndex(docCount, keys, offsets, counts, mask, postings);
            }
        }

        private static int encodeTrigram(String s, int pos) {
            int c0 = s.charAt(pos);
            int c1 = s.charAt(pos + 1);
            int c2 = s.charAt(pos + 2);
            if ((c0 | c1 | c2) >= 128) return 0;
            return ((c0 << 14) | (c1 << 7) | c2) + 1;
        }

        private static boolean isPureAscii(String s) {
            for (int i = 0, n = s.length(); i < n; i++) {
                if (s.charAt(i) >= 128) return false;
            }
            return true;
        }

        private static int mixHash(int x) {
            int h = x * 0x9E3779B9;
            return h ^ (h >>> 16);
        }

        private static int tableSizeFor(int expected) {
            long needed = Math.max(64L, ((long) expected * 3L) / 2L + 2L);
            if (needed >= (1L << 24)) return 1 << 24;
            return Math.max(64, Integer.highestOneBit((int) needed - 1) << 1);
        }
    }

    private record KubeJsScript(
            String relativePath,
            String filename,
            String scope,
            long bytes,
            int lineCount,
            List<String> actions,
            List<String> lines,
            String[] lineActions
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
