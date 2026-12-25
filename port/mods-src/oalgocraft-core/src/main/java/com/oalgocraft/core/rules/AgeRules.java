package com.oalgocraft.core.rules;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/**
 * Immutable, side-independent view of {@code config/oalgocraft/ages.json}.
 * <p>
 * Deliberately free of Minecraft classes so the resolution order can be unit tested in plain JUnit.
 * Resolution order (DEV_CONTRACT): exempt_items -> items (exact) -> patterns (glob, first match in order)
 * -> tags (first matching tag in file order) -> namespaces -> fallback_age.
 */
public final class AgeRules {

    public record AgeInfo(int id, String key, String name, int color) {
    }

    public enum Source { EXEMPT, ITEM, ID, PATTERN, TAG, NAMESPACE, FALLBACK }

    /** Result of resolving one item id. {@code age == 0} means "never locked". */
    public record Resolution(int age, Source source, String rule) {
        public String describe() {
            return switch (source) {
                case EXEMPT -> "exempt_items (" + rule + ")";
                case ITEM -> "items";
                case ID -> "ids";
                case PATTERN -> "pattern " + rule;
                case TAG -> "tag #" + rule;
                case NAMESPACE -> "namespace " + rule;
                case FALLBACK -> "fallback_age";
            };
        }
    }

    private record GlobRule(String glob, int age) {
    }

    private record TagRule(String tag, int age) {
    }

    public static final int DEFAULT_MAX_AGE = 16;
    private static final String[] DEFAULT_KEYS = {"primitive", "stone", "copper", "bronze", "iron", "medieval",
            "renaissance", "industrial", "electrical", "atomic", "futuristic", "cosmic", "divine", "dimensional",
            "oblivion", "singularity"};

    private final List<AgeInfo> ages;
    private final AgeInfo[] ageById;
    private final int maxAge;
    private final int fallbackAge;
    private final boolean exemptCreative;
    private final Set<String> exemptIds;
    private final List<GlobRule> exemptGlobs;
    private final Map<String, Integer> items;
    private final List<GlobRule> patterns;
    private final List<TagRule> tags;
    private final Map<String, Integer> namespaces;
    private final Map<String, Integer> dimensions;
    private final boolean gateNaturalMonsterSpawns;
    private final StructureRules structures;
    private final List<String> warnings;
    private final String rawJson;

    private AgeRules(List<AgeInfo> ages, int fallbackAge, boolean exemptCreative, Set<String> exemptIds,
                     List<GlobRule> exemptGlobs, Map<String, Integer> items, List<GlobRule> patterns,
                     List<TagRule> tags, Map<String, Integer> namespaces, Map<String, Integer> dimensions,
                     boolean gateNaturalMonsterSpawns, StructureRules structures, List<String> warnings, String rawJson) {
        this.ages = List.copyOf(ages);
        this.maxAge = ages.isEmpty() ? DEFAULT_MAX_AGE : ages.stream().mapToInt(AgeInfo::id).max().orElse(DEFAULT_MAX_AGE);
        AgeInfo[] byId = new AgeInfo[this.maxAge + 1];
        for (AgeInfo a : this.ages) {
            int id = a.id();
            if (id >= 0 && id < byId.length && byId[id] == null) {
                byId[id] = a;
            }
        }
        this.ageById = byId;
        this.fallbackAge = fallbackAge;
        this.exemptCreative = exemptCreative;
        this.exemptIds = Set.copyOf(exemptIds);
        this.exemptGlobs = List.copyOf(exemptGlobs);
        this.items = Map.copyOf(items);
        this.patterns = List.copyOf(patterns);
        this.tags = List.copyOf(tags);
        this.namespaces = Map.copyOf(namespaces);
        this.dimensions = Map.copyOf(dimensions);
        this.gateNaturalMonsterSpawns = gateNaturalMonsterSpawns;
        this.structures = structures;
        this.warnings = List.copyOf(warnings);
        this.rawJson = rawJson;
    }

    // ------------------------------------------------------------------ parsing

    /** Rules used when no (valid) ages.json exists: the 16 default ages, nothing locked. */
    public static AgeRules permissiveDefaults() {
        return new AgeRules(defaultAges(), 1, true, Set.of(), List.of(), Map.of(), List.of(), List.of(), Map.of(),
                Map.of(), false, StructureRules.none(), List.of("ages.json missing or invalid - nothing is locked"), "{}");
    }

    public static AgeRules parse(String json) {
        JsonElement root;
        try {
            root = JsonParser.parseString(json);
        } catch (RuntimeException e) {
            throw new IllegalArgumentException("ages.json is not valid JSON: " + e.getMessage(), e);
        }
        if (!root.isJsonObject()) throw new IllegalArgumentException("ages.json root must be a JSON object");
        JsonObject o = root.getAsJsonObject();
        List<String> warnings = new ArrayList<>();

        List<AgeInfo> ages = new ArrayList<>();
        if (o.has("ages") && o.get("ages").isJsonArray()) {
            for (JsonElement e : o.getAsJsonArray("ages")) {
                if (!e.isJsonObject()) continue;
                JsonObject a = e.getAsJsonObject();
                int id = intOr(a, "id", -1);
                if (id < 1) {
                    warnings.add("age entry without valid id ignored: " + a);
                    continue;
                }
                String key = strOr(a, "key", id <= DEFAULT_KEYS.length ? DEFAULT_KEYS[id - 1] : "age" + id);
                String name = strOr(a, "name", "Age " + id);
                int color = parseColor(strOr(a, "color", "#FFFFFF"));
                ages.add(new AgeInfo(id, key, name, color));
            }
            ages.sort((x, y) -> Integer.compare(x.id(), y.id()));
        }
        if (ages.isEmpty()) ages = defaultAges();
        int max = ages.stream().mapToInt(AgeInfo::id).max().orElse(DEFAULT_MAX_AGE);

        int fallback = clamp(intOr(o, "fallback_age", max), max, warnings, "fallback_age");
        boolean exemptCreative = !o.has("exempt_creative") || o.get("exempt_creative").getAsBoolean();

        Set<String> exemptIds = new HashSet<>();
        List<GlobRule> exemptGlobs = new ArrayList<>();
        if (o.has("exempt_items") && o.get("exempt_items").isJsonArray()) {
            for (JsonElement e : o.getAsJsonArray("exempt_items")) {
                if (!e.isJsonPrimitive()) continue;
                String raw = e.getAsString();
                if (isGlob(raw)) exemptGlobs.add(new GlobRule(normalizeGlob(raw), 0));
                else exemptIds.add(normalizeId(raw));
            }
        }

        Map<String, Integer> items = new HashMap<>();
        for (Map.Entry<String, Integer> en : readAgeMap(o.get("items"), max, warnings, "items").entrySet()) {
            items.put(normalizeId(en.getKey()), en.getValue());
        }

        List<GlobRule> patterns = new ArrayList<>();
        for (Map.Entry<String, Integer> en : readAgeMap(o.get("patterns"), max, warnings, "patterns").entrySet()) {
            String g = normalizeGlob(en.getKey());
            patterns.add(new GlobRule(g, en.getValue()));
        }

        List<TagRule> tags = new ArrayList<>();
        for (Map.Entry<String, Integer> en : readAgeMap(o.get("tags"), max, warnings, "tags").entrySet()) {
            String t = en.getKey().trim();
            if (t.startsWith("#")) t = t.substring(1);
            tags.add(new TagRule(normalizeId(t), en.getValue()));
        }

        Map<String, Integer> namespaces = new HashMap<>();
        for (Map.Entry<String, Integer> en : readAgeMap(o.get("namespaces"), max, warnings, "namespaces").entrySet()) {
            String ns = en.getKey().trim().toLowerCase(Locale.ROOT);
            if (ns.endsWith(":")) ns = ns.substring(0, ns.length() - 1);
            namespaces.put(ns, en.getValue());
        }

        Map<String, Integer> dims = new HashMap<>();
        for (Map.Entry<String, Integer> en : readAgeMap(o.get("dimensions"), max, warnings, "dimensions").entrySet()) {
            dims.put(normalizeId(en.getKey()), en.getValue());
        }

        boolean gateSpawns = !o.has("gate_natural_monster_spawns") || o.get("gate_natural_monster_spawns").getAsBoolean();

        StructureRules structures = StructureRules.parse(o.get("structures"), max, warnings);

        return new AgeRules(ages, fallback, exemptCreative, exemptIds, exemptGlobs, items, patterns, tags, namespaces,
                dims, gateSpawns, structures, warnings, json);
    }

    /**
     * Reads either an object {"key": age, ...} (file order preserved) or an array of
     * {"pattern"/"glob"/"tag"/"id"/"match": key, "age": n} objects or [key, age] pairs.
     */
    static LinkedHashMap<String, Integer> readAgeMap(JsonElement el, int max, List<String> warnings, String what) {
        LinkedHashMap<String, Integer> out = new LinkedHashMap<>();
        if (el == null || el.isJsonNull()) return out;
        if (el.isJsonObject()) {
            for (Map.Entry<String, JsonElement> e : el.getAsJsonObject().entrySet()) {
                Integer age = ageValue(e.getValue());
                if (age == null) {
                    warnings.add(what + ": non-numeric age for '" + e.getKey() + "' ignored");
                    continue;
                }
                out.putIfAbsent(e.getKey(), clamp(age, max, warnings, what + "." + e.getKey()));
            }
        } else if (el.isJsonArray()) {
            for (JsonElement e : el.getAsJsonArray()) {
                String key = null;
                Integer age = null;
                if (e.isJsonArray() && e.getAsJsonArray().size() >= 2) {
                    JsonArray a = e.getAsJsonArray();
                    key = a.get(0).getAsString();
                    age = ageValue(a.get(1));
                } else if (e.isJsonObject()) {
                    JsonObject a = e.getAsJsonObject();
                    for (String k : new String[]{"pattern", "glob", "tag", "id", "match", "namespace", "dimension"}) {
                        if (a.has(k) && a.get(k).isJsonPrimitive()) {
                            key = a.get(k).getAsString();
                            break;
                        }
                    }
                    age = ageValue(a.get("age"));
                }
                if (key == null || age == null) {
                    warnings.add(what + ": unrecognised entry ignored: " + e);
                    continue;
                }
                out.putIfAbsent(key, clamp(age, max, warnings, what + "." + key));
            }
        } else {
            warnings.add(what + ": expected object or array");
        }
        return out;
    }

    private static Integer ageValue(JsonElement e) {
        if (e == null || !e.isJsonPrimitive()) return null;
        JsonPrimitive p = e.getAsJsonPrimitive();
        try {
            if (p.isNumber()) return p.getAsInt();
            if (p.isString()) return Integer.parseInt(p.getAsString().trim());
        } catch (NumberFormatException ignored) {
        }
        return null;
    }

    private static int clamp(int age, int max, List<String> warnings, String what) {
        if (age < 0 || age > max) {
            warnings.add(what + ": age " + age + " out of range 0.." + max + ", clamped");
            return Math.max(0, Math.min(max, age));
        }
        return age;
    }

    private static int intOr(JsonObject o, String k, int def) {
        try {
            return o.has(k) && o.get(k).isJsonPrimitive() ? o.get(k).getAsInt() : def;
        } catch (RuntimeException e) {
            return def;
        }
    }

    private static String strOr(JsonObject o, String k, String def) {
        return o.has(k) && o.get(k).isJsonPrimitive() ? o.get(k).getAsString() : def;
    }

    private static int parseColor(String s) {
        try {
            String h = s.trim();
            if (h.startsWith("#")) h = h.substring(1);
            if (h.startsWith("0x")) h = h.substring(2);
            return Integer.parseInt(h, 16) & 0xFFFFFF;
        } catch (RuntimeException e) {
            return 0xFFFFFF;
        }
    }

    private static List<AgeInfo> defaultAges() {
        List<AgeInfo> l = new ArrayList<>();
        for (int i = 0; i < DEFAULT_KEYS.length; i++) {
            String k = DEFAULT_KEYS[i];
            l.add(new AgeInfo(i + 1, k, Character.toUpperCase(k.charAt(0)) + k.substring(1) + " Age", 0xFFFFFF));
        }
        return l;
    }

    /** "stone" -> "minecraft:stone"; lower-cases and trims. */
    public static String normalizeId(String id) {
        String s = id.trim().toLowerCase(Locale.ROOT);
        return s.indexOf(':') < 0 ? "minecraft:" + s : s;
    }

    static String normalizeGlob(String g) {
        String s = g.trim().toLowerCase(Locale.ROOT);
        // a glob without a namespace part matches in every namespace ("*_pickaxe" -> "*:*_pickaxe")
        return s.indexOf(':') < 0 && !s.startsWith("*") ? "*:" + s : s;
    }

    private static boolean isGlob(String s) {
        return s.indexOf('*') >= 0 || s.indexOf('?') >= 0;
    }

    /**
     * Zero-allocation wildcard glob matcher matching {@link #globToRegex} semantics exactly:
     * {@code '*'} matches any run of characters, {@code '?'} matches one character, everything else literal.
     */
    static boolean globMatches(String glob, String text) {
        int g = 0, t = 0;
        int gLen = glob.length(), tLen = text.length();
        int starIdx = -1, matchIdx = 0;
        while (t < tLen) {
            if (g < gLen) {
                char gc = glob.charAt(g);
                if (gc == '*') {
                    starIdx = g++;
                    matchIdx = t;
                    continue;
                }
                if (gc == '?' || gc == text.charAt(t)) {
                    g++;
                    t++;
                    continue;
                }
            }
            if (starIdx != -1) {
                g = starIdx + 1;
                t = ++matchIdx;
            } else {
                return false;
            }
        }
        while (g < gLen && glob.charAt(g) == '*') {
            g++;
        }
        return g == gLen;
    }

    /** Glob -> regex: '*' any run of characters, '?' one character, everything else literal. */
    static Pattern globToRegex(String glob) {
        StringBuilder sb = new StringBuilder();
        StringBuilder lit = new StringBuilder();
        for (char c : glob.toCharArray()) {
            if (c == '*' || c == '?') {
                if (!lit.isEmpty()) {
                    sb.append(Pattern.quote(lit.toString()));
                    lit.setLength(0);
                }
                sb.append(c == '*' ? ".*" : ".");
            } else {
                lit.append(c);
            }
        }
        if (!lit.isEmpty()) sb.append(Pattern.quote(lit.toString()));
        return Pattern.compile(sb.toString());
    }

    // ------------------------------------------------------------------ resolution

    /**
     * @param itemId   full item id, e.g. "minecraft:diamond_pickaxe"
     * @param itemTags ids of the item tags the item is in (without '#'), may be empty
     */
    public Resolution resolve(String itemId, Collection<String> itemTags) {
        return resolveInternal(itemId, itemTags, null);
    }

    /**
     * Resolves an item id while deferring {@code itemTagsSupplier} until the tag-rule stage (step 4),
     * avoiding tag collection when an exempt rule, exact item rule, or pattern already matches.
     */
    public Resolution resolve(String itemId, Supplier<Collection<String>> itemTagsSupplier) {
        return resolveInternal(itemId, null, itemTagsSupplier);
    }

    private Resolution resolveInternal(String itemId, Collection<String> itemTags,
                                       Supplier<Collection<String>> itemTagsSupplier) {
        String id = normalizeId(itemId);
        if (exemptIds.contains(id)) return new Resolution(0, Source.EXEMPT, id);
        for (GlobRule g : exemptGlobs) {
            if (globMatches(g.glob(), id)) return new Resolution(0, Source.EXEMPT, g.glob());
        }
        Integer exact = items.get(id);
        if (exact != null) return new Resolution(exact, Source.ITEM, id);
        for (GlobRule g : patterns) {
            if (globMatches(g.glob(), id)) return new Resolution(g.age(), Source.PATTERN, g.glob());
        }
        if (!tags.isEmpty()) {
            Collection<String> resolvedTags = itemTags != null
                    ? itemTags
                    : (itemTagsSupplier != null ? itemTagsSupplier.get() : null);
            if (resolvedTags != null && !resolvedTags.isEmpty()) {
                Set<String> set = resolvedTags instanceof Set<String> s ? s : new HashSet<>(resolvedTags);
                for (TagRule t : tags) {
                    if (set.contains(t.tag())) return new Resolution(t.age(), Source.TAG, t.tag());
                }
            }
        }
        int colon = id.indexOf(':');
        String ns = id.substring(0, colon);
        Integer nsAge = namespaces.get(ns);
        if (nsAge != null) return new Resolution(nsAge, Source.NAMESPACE, ns);
        return new Resolution(fallbackAge, Source.FALLBACK, null);
    }

    /**
     * Resolves the Age of a component-addressed guide book (e.g. {@code modonomicon:modonomicon} with
     * {@code modonomicon:book_id = "nourished:nourished_guide"}, or {@code patchouli:guide_book} with
     * {@code patchouli:book = "enderio:guide"}). Uses standard item resolution (exempt -> exact -> pattern ->
     * book's namespace -> fallback_age) so unmapped mod books default to {@code fallback_age}.
     */
    public Resolution resolveBook(String bookId) {
        if (bookId == null || bookId.isBlank()) {
            return new Resolution(fallbackAge, Source.FALLBACK, null);
        }
        return resolve(bookId, List.of());
    }

    /**
     * Age of a mod by its namespace, as used for natural monster spawns. A namespace with no rule gives 1: mods that add
     * only mobs (no items) are never mapped, and fallback_age (16) would keep their monsters away until the last Age.
     */
    public int namespaceAge(String namespace) {
        Integer age = namespaces.get(namespace);
        return age != null ? age : 1;
    }

    /** ages.json "gate_natural_monster_spawns" (default true): see SpawnGateEvents. */
    public boolean gateNaturalMonsterSpawns() {
        return gateNaturalMonsterSpawns;
    }

    public boolean usesTags() {
        return !tags.isEmpty();
    }

    /** The "structures" section: which Age a structure belongs to (see StructureRules, StructureGate). */
    public StructureRules structures() {
        return structures;
    }

    /** Minimum age to enter a dimension; unlisted dimensions use fallback_age. */
    public int dimensionAge(String dimensionId) {
        Integer a = dimensions.get(normalizeId(dimensionId));
        return a != null ? a : fallbackAge;
    }

    public boolean isDimensionListed(String dimensionId) {
        return dimensions.containsKey(normalizeId(dimensionId));
    }

    // ------------------------------------------------------------------ ages

    public int maxAge() {
        return maxAge;
    }

    public int fallbackAge() {
        return fallbackAge;
    }

    public boolean exemptCreative() {
        return exemptCreative;
    }

    public List<AgeInfo> ages() {
        return ages;
    }

    public AgeInfo age(int id) {
        if (id >= 0 && id < ageById.length) {
            AgeInfo info = ageById[id];
            if (info != null) return info;
        }
        return new AgeInfo(id, "age" + id, "Age " + id, 0xFFFFFF);
    }

    public String ageName(int id) {
        return age(id).name();
    }

    public List<String> warnings() {
        return Collections.unmodifiableList(warnings);
    }

    public String rawJson() {
        return rawJson;
    }

    public Map<String, Integer> dimensions() {
        return dimensions;
    }

    public String summary() {
        return String.format(Locale.ROOT, "%d ages, fallback_age=%d, %d exempt, %d items, %d patterns, %d tags, %d namespaces, %d dimensions",
                ages.size(), fallbackAge, exemptIds.size() + exemptGlobs.size(), items.size(), patterns.size(), tags.size(),
                namespaces.size(), dimensions.size()) + "; " + structures.summary();
    }
}
