package com.oalgocraft.core.rules;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

/**
 * The {@code "structures"} section of ages.json: the Age a player needs before a structure counts as open to them.
 * Structures still generate for everyone (generation is shared by the whole world); the core mod refuses a player
 * whose Age is lower to locate it, enter its pieces or use and break blocks inside them (see StructureGate).
 * <p>
 * Resolution order, like items: {@code ids} (exact) -> {@code patterns} (glob, first match in file order) ->
 * {@code tags} (structure tags, first matching tag in file order) -> {@code namespaces} -> {@code fallback_age}.
 * The structure fallback is 1 (open), not 16: a structure nobody mapped should not wall players out of a village.
 * {@code scripts/validate_ages.py} makes sure every structure namespace in the registry has an explicit rule.
 */
public final class StructureRules {

    private record GlobRule(String glob, int age) {
    }

    private record TagRule(String tag, int age) {
    }

    private final boolean enabled;
    private final boolean blockLocate;
    private final boolean blockEntry;
    private final boolean blockInteraction;
    private final int fallbackAge;
    private final Map<String, Integer> ids;
    private final List<GlobRule> patterns;
    private final List<TagRule> tags;
    private final Map<String, Integer> namespaces;
    private final int highestAge;

    private StructureRules(boolean enabled, boolean blockLocate, boolean blockEntry, boolean blockInteraction,
                           int fallbackAge, Map<String, Integer> ids, List<GlobRule> patterns, List<TagRule> tags,
                           Map<String, Integer> namespaces) {
        this.enabled = enabled;
        this.blockLocate = blockLocate;
        this.blockEntry = blockEntry;
        this.blockInteraction = blockInteraction;
        this.fallbackAge = fallbackAge;
        this.ids = Map.copyOf(ids);
        this.patterns = List.copyOf(patterns);
        this.tags = List.copyOf(tags);
        this.namespaces = Map.copyOf(namespaces);
        int hi = fallbackAge;
        for (int a : ids.values()) hi = Math.max(hi, a);
        for (GlobRule g : patterns) hi = Math.max(hi, g.age());
        for (TagRule t : tags) hi = Math.max(hi, t.age());
        for (int a : namespaces.values()) hi = Math.max(hi, a);
        this.highestAge = hi;
    }

    /** No section: nothing is gated. */
    public static StructureRules none() {
        return new StructureRules(false, false, false, false, 1, Map.of(), List.of(), List.of(), Map.of());
    }

    static StructureRules parse(JsonElement el, int max, List<String> warnings) {
        if (el == null || el.isJsonNull()) return none();
        if (!el.isJsonObject()) {
            warnings.add("structures: expected an object, structure gating is off");
            return none();
        }
        JsonObject o = el.getAsJsonObject();
        boolean enabled = bool(o, "enabled", true);
        int fallback = intOr(o, "fallback_age", 1);
        if (fallback < 1 || fallback > max) {
            warnings.add("structures.fallback_age: " + fallback + " out of range 1.." + max + ", clamped");
            fallback = Math.max(1, Math.min(max, fallback));
        }

        Map<String, Integer> ids = new HashMap<>();
        for (Map.Entry<String, Integer> en : AgeRules.readAgeMap(o.get("ids"), max, warnings, "structures.ids").entrySet()) {
            ids.put(AgeRules.normalizeId(en.getKey()), en.getValue());
        }
        List<GlobRule> patterns = new ArrayList<>();
        for (Map.Entry<String, Integer> en : AgeRules.readAgeMap(o.get("patterns"), max, warnings, "structures.patterns").entrySet()) {
            String g = AgeRules.normalizeGlob(en.getKey());
            patterns.add(new GlobRule(g, en.getValue()));
        }
        List<TagRule> tags = new ArrayList<>();
        for (Map.Entry<String, Integer> en : AgeRules.readAgeMap(o.get("tags"), max, warnings, "structures.tags").entrySet()) {
            String t = en.getKey().trim();
            if (t.startsWith("#")) t = t.substring(1);
            tags.add(new TagRule(AgeRules.normalizeId(t), en.getValue()));
        }
        Map<String, Integer> namespaces = new HashMap<>();
        for (Map.Entry<String, Integer> en : AgeRules.readAgeMap(o.get("namespaces"), max, warnings, "structures.namespaces").entrySet()) {
            String ns = en.getKey().trim().toLowerCase(Locale.ROOT);
            if (ns.endsWith(":")) ns = ns.substring(0, ns.length() - 1);
            namespaces.put(ns, en.getValue());
        }
        return new StructureRules(enabled, bool(o, "block_locate", true), bool(o, "block_entry", true),
                bool(o, "block_interaction", true), fallback, ids, patterns, tags, namespaces);
    }

    /**
     * @param structureId full structure id, e.g. "dungeons_arise_seven_seas:victory_frigate"
     * @param structureTags ids of the structure tags it is in (without '#'), may be empty
     */
    public AgeRules.Resolution resolve(String structureId, Collection<String> structureTags) {
        return resolveInternal(structureId, structureTags, null);
    }

    /**
     * Resolves a structure id while deferring {@code structureTagsSupplier} until the tag-rule stage,
     * avoiding tag collection when an exact id or pattern already matches.
     */
    public AgeRules.Resolution resolve(String structureId, Supplier<Collection<String>> structureTagsSupplier) {
        return resolveInternal(structureId, null, structureTagsSupplier);
    }

    private AgeRules.Resolution resolveInternal(String structureId, Collection<String> structureTags,
                                                Supplier<Collection<String>> structureTagsSupplier) {
        String id = AgeRules.normalizeId(structureId);
        Integer exact = ids.get(id);
        if (exact != null) return new AgeRules.Resolution(exact, AgeRules.Source.ID, id);
        for (GlobRule g : patterns) {
            if (AgeRules.globMatches(g.glob(), id)) return new AgeRules.Resolution(g.age(), AgeRules.Source.PATTERN, g.glob());
        }
        if (!tags.isEmpty()) {
            Collection<String> resolvedTags = structureTags != null
                    ? structureTags
                    : (structureTagsSupplier != null ? structureTagsSupplier.get() : null);
            if (resolvedTags != null && !resolvedTags.isEmpty()) {
                if (resolvedTags instanceof Set<String> set) {
                    for (TagRule t : tags) {
                        if (set.contains(t.tag())) return new AgeRules.Resolution(t.age(), AgeRules.Source.TAG, t.tag());
                    }
                } else if (tags.size() == 1 || resolvedTags.size() <= 4) {
                    for (TagRule t : tags) {
                        if (resolvedTags.contains(t.tag())) return new AgeRules.Resolution(t.age(), AgeRules.Source.TAG, t.tag());
                    }
                } else {
                    Set<String> set = new HashSet<>(resolvedTags);
                    for (TagRule t : tags) {
                        if (set.contains(t.tag())) return new AgeRules.Resolution(t.age(), AgeRules.Source.TAG, t.tag());
                    }
                }
            }
        }
        String ns = id.substring(0, id.indexOf(':'));
        Integer nsAge = namespaces.get(ns);
        if (nsAge != null) return new AgeRules.Resolution(nsAge, AgeRules.Source.NAMESPACE, ns);
        return new AgeRules.Resolution(fallbackAge, AgeRules.Source.FALLBACK, null);
    }

    public int age(String structureId, Collection<String> structureTags) {
        return resolve(structureId, structureTags).age();
    }

    /** Whether the section exists and is switched on. */
    public boolean enabled() {
        return enabled;
    }

    public boolean blockLocate() {
        return enabled && blockLocate;
    }

    public boolean blockEntry() {
        return enabled && blockEntry;
    }

    public boolean blockInteraction() {
        return enabled && blockInteraction;
    }

    public boolean usesTags() {
        return !tags.isEmpty();
    }

    public int fallbackAge() {
        return fallbackAge;
    }

    /** Highest Age any rule gives: a player at or above it can never be refused, so the checks skip them. */
    public int highestAge() {
        return enabled ? highestAge : 0;
    }

    public String summary() {
        if (!enabled) return "structure gating off";
        return String.format(Locale.ROOT, "structures: %d ids, %d patterns, %d tags, %d namespaces, fallback_age=%d",
                ids.size(), patterns.size(), tags.size(), namespaces.size(), fallbackAge);
    }

    private static boolean bool(JsonObject o, String k, boolean def) {
        try {
            return o.has(k) && o.get(k).isJsonPrimitive() ? o.get(k).getAsBoolean() : def;
        } catch (RuntimeException e) {
            return def;
        }
    }

    private static int intOr(JsonObject o, String k, int def) {
        try {
            return o.has(k) && o.get(k).isJsonPrimitive() ? o.get(k).getAsInt() : def;
        } catch (RuntimeException e) {
            return def;
        }
    }
}
