package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Pure-Java, server-safe catalog reader for FBX avatar {@code <model>.json} metadata and
 * GoGoLoco pose options.
 *
 * <p>Uses only Gson and {@link java.nio.file.Files} with ZERO {@code dev.fbxskins.*} or client
 * rendering dependencies, so dedicated servers, RPC handlers, unit tests, and AI companion prompts
 * can inspect Outfit Sets, toggles, sliders, expressions, material swaps, and GoGoLoco options
 * safely in any distribution.
 */
public final class FbxModelCatalogReader {
    public static final float MIN_HEIGHT_OFFSET = -1.0f;
    public static final float MAX_HEIGHT_OFFSET = 1.5f;
    public static final float HEIGHT_OFFSET_STEP = 0.1f;
    public static final int MAX_SYNCED_CATALOG_BYTES = 32 * 1024;
    public static final int MAX_SYNCED_CATALOG_ITEMS = 256;
    public static final int MAX_SYNCED_PRESET_TARGETS = 128;
    public static final int MAX_SYNCED_DEFAULT_MENU_ENTRIES = 256;
    public static final int MAX_SYNCED_CACHE_MODELS = 64;
    private static final float FLOAT_TOLERANCE = 0.02f;
    private static final int MAX_JSON_BYTES = 4 * 1024 * 1024;
    private static final long MAX_ZIP_BYTES = 128L * 1024L * 1024L;
    private static final int MAX_DISK_CACHE_ENTRIES = 256;
    private static final int INDEX_CACHE_SIZE = 64;
    private static final int INDEX_CACHE_MASK = INDEX_CACHE_SIZE - 1;

    private static final ConcurrentHashMap<Path, CachedCatalog> CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<ModelPathKey, CachedCatalog> MODEL_PATH_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, SyncedCatalog> SYNCED_CACHE = new ConcurrentHashMap<>();
    private static final AtomicReferenceArray<CatalogIndexSlot> INDEX_CACHE =
            new AtomicReferenceArray<>(INDEX_CACHE_SIZE);
    private static final AtomicLong DISK_PARSE_COUNT = new AtomicLong(0L);
    private static volatile Path cachedDefaultGameDir = null;
    private static volatile Path gameDirOverrideForTest = null;

    private record ModelPathKey(Path gameDir, String lowerModelKey) {
    }

    private record CachedCatalog(
            Path path,
            FileTime mtime,
            long size,
            boolean fromConfigRoot,
            boolean isZip,
            ModelCatalog catalog
    ) {
    }

    private record ResolvedSettings(Path path, boolean fromConfigRoot) {
    }

    private record CatalogIndexSlot(WeakReference<ModelCatalog> ref, CatalogIndex index) {
    }

    private record IndexedItem(
            CatalogItem item,
            String normLabel,
            String normPath,
            List<String> labelTokens,
            List<String> pathTokens
    ) {
    }

    private static final class SearchBucket {
        static final SearchBucket EMPTY = new SearchBucket(List.of());

        final IndexedItem[] items;
        final Map<String, CatalogItem> byExactPath;
        final Map<String, CatalogItem> byLowerPath;
        final Map<String, CatalogItem> byLowerLabel;
        final Map<String, CatalogItem> byNormExact;

        SearchBucket(List<CatalogItem> source) {
            int n = source.size();
            if (n == 0) {
                this.items = new IndexedItem[0];
                this.byExactPath = Map.of();
                this.byLowerPath = Map.of();
                this.byLowerLabel = Map.of();
                this.byNormExact = Map.of();
                return;
            }
            IndexedItem[] arr = new IndexedItem[n];
            Map<String, CatalogItem> exactPath = new HashMap<>(n * 2);
            Map<String, CatalogItem> lowerPath = new HashMap<>(n * 2);
            Map<String, CatalogItem> lowerLabel = new HashMap<>(n * 2);
            Map<String, CatalogItem> normExact = new HashMap<>(n * 4);
            for (int i = 0; i < n; i++) {
                CatalogItem item = source.get(i);
                String path = item.path();
                String label = item.label();
                exactPath.putIfAbsent(path, item);
                lowerPath.putIfAbsent(path.toLowerCase(Locale.ROOT), item);
                lowerLabel.putIfAbsent(label.toLowerCase(Locale.ROOT), item);
                String normLeaf = normalizeAlphaNum(label);
                String normFull = normalizeAlphaNum(path);
                if (!normLeaf.isEmpty()) {
                    normExact.putIfAbsent(normLeaf, item);
                }
                if (!normFull.isEmpty()) {
                    normExact.putIfAbsent(normFull, item);
                }
                arr[i] = new IndexedItem(item, normLeaf, normFull, tokenize(label), tokenize(path));
            }
            this.items = arr;
            this.byExactPath = exactPath;
            this.byLowerPath = lowerPath;
            this.byLowerLabel = lowerLabel;
            this.byNormExact = normExact;
        }

        Optional<CatalogItem> match(String query) {
            if (items.length == 0 || query == null || isBlankFast(query)) {
                return Optional.empty();
            }
            String q = trimFast(query);
            // 1. Exact path match
            CatalogItem hit = byExactPath.get(q);
            if (hit != null) {
                return Optional.of(hit);
            }
            // 2. Case-insensitive path match
            String lowerQ = q.toLowerCase(Locale.ROOT);
            hit = byLowerPath.get(lowerQ);
            if (hit != null) {
                return Optional.of(hit);
            }
            // 3. Exact case-insensitive leaf label match
            hit = byLowerLabel.get(lowerQ);
            if (hit != null) {
                return Optional.of(hit);
            }
            // 4. Normalized exact & substring match on leaf or full path
            String normQ = normalizeAlphaNum(q);
            if (normQ.isEmpty()) {
                return Optional.empty();
            }
            hit = byNormExact.get(normQ);
            if (hit != null) {
                return Optional.of(hit);
            }
            CatalogItem substringBest = null;
            int substringBestScore = -1;
            int normQLen = normQ.length();
            for (IndexedItem idx : items) {
                String normLeaf = idx.normLabel();
                if (!normLeaf.isEmpty() && (normLeaf.contains(normQ) || normQ.contains(normLeaf))) {
                    int s = 100 - Math.abs(normLeaf.length() - normQLen);
                    if (s > substringBestScore) {
                        substringBestScore = s;
                        substringBest = idx.item();
                    }
                } else {
                    String normPath = idx.normPath();
                    if (normPath.contains(normQ)) {
                        int s = 60 - Math.abs(normPath.length() - normQLen);
                        if (s > substringBestScore) {
                            substringBestScore = s;
                            substringBest = idx.item();
                        }
                    }
                }
            }
            if (substringBest != null) {
                return Optional.of(substringBest);
            }
            // 5. Bilingual token overlap with IT -> EN synonym expansion
            Set<String> expandedQueryTokens = expandBilingualTokens(q);
            if (expandedQueryTokens.isEmpty()) {
                return Optional.empty();
            }
            CatalogItem best = null;
            int bestScore = 0;
            for (IndexedItem idx : items) {
                List<String> leafTokens = idx.labelTokens();
                List<String> pathTokens = idx.pathTokens();
                int score = 0;
                for (String qt : expandedQueryTokens) {
                    int qtLen = qt.length();
                    for (int j = 0, ln = leafTokens.size(); j < ln; j++) {
                        String lt = leafTokens.get(j);
                        if (lt.equals(qt)) {
                            score += 5;
                        } else if (lt.length() >= 3 && qtLen >= 3 && (lt.startsWith(qt) || qt.startsWith(lt))) {
                            score += 3;
                        }
                    }
                    for (int j = 0, pn = pathTokens.size(); j < pn; j++) {
                        if (pathTokens.get(j).equals(qt)) {
                            score += 2;
                        }
                    }
                }
                if (score > bestScore) {
                    bestScore = score;
                    best = idx.item();
                }
            }
            return bestScore >= 4 && best != null ? Optional.of(best) : Optional.empty();
        }
    }

    private static final class CatalogIndex {
        static final CatalogIndex EMPTY = new CatalogIndex(
                List.of(), List.of(), List.of(), List.of(), List.of(), List.of(), List.of(),
                Map.of(), SearchBucket.EMPTY, SearchBucket.EMPTY, SearchBucket.EMPTY, SearchBucket.EMPTY
        );

        final List<CatalogItem> outfitSets;
        final List<CatalogItem> toggles;
        final List<CatalogItem> sliders;
        final List<CatalogItem> expressions;
        final List<CatalogItem> materialSwaps;
        final List<CatalogItem> poseTriggers;
        final List<CatalogItem> togglesAndSliders;
        final Map<String, Float> defaultEffectiveValues;
        final SearchBucket allBucket;
        final SearchBucket presetBucket;
        final SearchBucket toggleOrSliderBucket;
        final SearchBucket expressionBucket;

        private CatalogIndex(
                List<CatalogItem> outfitSets,
                List<CatalogItem> toggles,
                List<CatalogItem> sliders,
                List<CatalogItem> expressions,
                List<CatalogItem> materialSwaps,
                List<CatalogItem> poseTriggers,
                List<CatalogItem> togglesAndSliders,
                Map<String, Float> defaultEffectiveValues,
                SearchBucket allBucket,
                SearchBucket presetBucket,
                SearchBucket toggleOrSliderBucket,
                SearchBucket expressionBucket
        ) {
            this.outfitSets = outfitSets;
            this.toggles = toggles;
            this.sliders = sliders;
            this.expressions = expressions;
            this.materialSwaps = materialSwaps;
            this.poseTriggers = poseTriggers;
            this.togglesAndSliders = togglesAndSliders;
            this.defaultEffectiveValues = defaultEffectiveValues;
            this.allBucket = allBucket;
            this.presetBucket = presetBucket;
            this.toggleOrSliderBucket = toggleOrSliderBucket;
            this.expressionBucket = expressionBucket;
        }

        static CatalogIndex build(ModelCatalog catalog) {
            List<CatalogItem> items = catalog.items();
            if (items == null || items.isEmpty()) {
                return EMPTY;
            }
            List<CatalogItem> presets = new ArrayList<>();
            List<CatalogItem> toggles = new ArrayList<>();
            List<CatalogItem> sliders = new ArrayList<>();
            List<CatalogItem> expressions = new ArrayList<>();
            List<CatalogItem> swaps = new ArrayList<>();
            List<CatalogItem> poses = new ArrayList<>();
            List<CatalogItem> togglesAndSliders = new ArrayList<>();
            for (int i = 0, n = items.size(); i < n; i++) {
                CatalogItem item = items.get(i);
                if (item.isPreset()) {
                    presets.add(item);
                } else if (item.isPose()) {
                    poses.add(item);
                } else if (item.isSlider()) {
                    sliders.add(item);
                    togglesAndSliders.add(item);
                } else if (item.isToggle()) {
                    toggles.add(item);
                    togglesAndSliders.add(item);
                    if (item.isExpression()) {
                        expressions.add(item);
                    }
                    if (item.isMaterialSwap()) {
                        swaps.add(item);
                    }
                }
            }
            List<CatalogItem> uPresets = presets.isEmpty() ? List.of() : Collections.unmodifiableList(presets);
            List<CatalogItem> uToggles = toggles.isEmpty() ? List.of() : Collections.unmodifiableList(toggles);
            List<CatalogItem> uSliders = sliders.isEmpty() ? List.of() : Collections.unmodifiableList(sliders);
            List<CatalogItem> uExprs = expressions.isEmpty() ? List.of() : Collections.unmodifiableList(expressions);
            List<CatalogItem> uSwaps = swaps.isEmpty() ? List.of() : Collections.unmodifiableList(swaps);
            List<CatalogItem> uPoses = poses.isEmpty() ? List.of() : Collections.unmodifiableList(poses);
            List<CatalogItem> uToggleSliders = togglesAndSliders.isEmpty()
                    ? List.of() : Collections.unmodifiableList(togglesAndSliders);
            Map<String, Float> defEff = computeEffectiveValuesUncached(items, catalog.defaultMenuState(), null);
            return new CatalogIndex(
                    uPresets,
                    uToggles,
                    uSliders,
                    uExprs,
                    uSwaps,
                    uPoses,
                    uToggleSliders,
                    defEff,
                    new SearchBucket(items),
                    new SearchBucket(uPresets),
                    new SearchBucket(uToggleSliders),
                    new SearchBucket(uExprs)
            );
        }
    }

    private static CatalogIndex indexFor(ModelCatalog catalog) {
        if (catalog == null || catalog.items().isEmpty()) {
            return CatalogIndex.EMPTY;
        }
        int slotIdx = System.identityHashCode(catalog) & INDEX_CACHE_MASK;
        CatalogIndexSlot slot = INDEX_CACHE.getAcquire(slotIdx);
        if (slot != null && slot.ref().get() == catalog) {
            return slot.index();
        }
        CatalogIndex built = CatalogIndex.build(catalog);
        INDEX_CACHE.setRelease(slotIdx, new CatalogIndexSlot(new WeakReference<>(catalog), built));
        return built;
    }

    private static Map<String, Float> computeEffectiveValuesUncached(
            List<CatalogItem> items,
            Map<String, Float> defaultMenuState,
            Map<String, Float> entityOverrides
    ) {
        int defSize = defaultMenuState == null ? 0 : defaultMenuState.size();
        int ovSize = entityOverrides == null ? 0 : entityOverrides.size();
        Map<String, Float> mergedExact = (defSize + ovSize == 0)
                ? Map.of() : new HashMap<>((defSize + ovSize) * 2 + 2);
        Map<String, Float> mergedLower = (defSize + ovSize == 0)
                ? Map.of() : new HashMap<>((defSize + ovSize) * 2 + 2);
        if (defSize > 0) {
            for (Map.Entry<String, Float> e : defaultMenuState.entrySet()) {
                if (e.getKey() != null && e.getValue() != null && Float.isFinite(e.getValue())) {
                    mergedExact.put(e.getKey(), e.getValue());
                    mergedLower.put(e.getKey().toLowerCase(Locale.ROOT), e.getValue());
                }
            }
        }
        if (ovSize > 0) {
            for (Map.Entry<String, Float> e : entityOverrides.entrySet()) {
                if (e.getKey() != null && e.getValue() != null && Float.isFinite(e.getValue())) {
                    mergedExact.put(e.getKey(), e.getValue());
                    mergedLower.put(e.getKey().toLowerCase(Locale.ROOT), e.getValue());
                }
            }
        }

        Map<String, Float> effective = new LinkedHashMap<>(items.size() * 2 + 2);
        Map<String, String> groupWinner = null;
        for (int i = 0, n = items.size(); i < n; i++) {
            CatalogItem item = items.get(i);
            if (item.isPreset() || item.isPose()) {
                continue;
            }
            Float saved = null;
            if (!mergedExact.isEmpty()) {
                saved = mergedExact.get(item.path());
                if (saved == null) {
                    saved = mergedLower.get(item.path().toLowerCase(Locale.ROOT));
                }
            }
            float val = saved != null ? saved : item.defaultEffectiveValue();
            if (item.isSlider()) {
                val = clampRange(val, item.min(), item.max());
            } else {
                val = val > 0.5f ? 1.0f : 0.0f;
                if (val > 0.5f && !item.group().isEmpty()) {
                    if (groupWinner == null) {
                        groupWinner = new HashMap<>();
                    }
                    groupWinner.put(item.group(), item.path());
                }
            }
            effective.put(item.path(), val);
        }

        if (groupWinner != null) {
            for (int i = 0, n = items.size(); i < n; i++) {
                CatalogItem item = items.get(i);
                if (item.isToggle() && !item.group().isEmpty()) {
                    String winner = groupWinner.get(item.group());
                    if (winner != null && !winner.equals(item.path())) {
                        effective.put(item.path(), 0.0f);
                    }
                }
            }
        }
        return Collections.unmodifiableMap(effective);
    }

    /**
     * Optional companion runtime metadata injected into LLM prompt context blocks &amp; catalog JSON.
     */
    public record PromptContextExtras(
            boolean autoEmotes,
            boolean autoIdlePose,
            int idleDelaySec,
            List<String> favoriteOutfitSlots,
            String catalogSource
    ) {
        public static final PromptContextExtras DEFAULT =
                new PromptContextExtras(true, true, 20, List.of(), "");

        public PromptContextExtras {
            idleDelaySec = Math.max(0, idleDelaySec);
            favoriteOutfitSlots = favoriteOutfitSlots == null ? List.of() : List.copyOf(favoriteOutfitSlots);
            catalogSource = catalogSource == null ? "" : catalogSource.trim();
        }
    }

    /**
     * In-memory catalog entry populated from a client-to-server {@code FbxCatalogSyncPayload}
     * for dedicated servers that do not host client {@code config/fbxskins/<model>/<model>.json} files.
     */
    public record SyncedCatalog(String modelKey, ModelCatalog catalog, UUID uploaderUuid, long syncedAtMs) {
    }

    /**
     * Metadata for a single menu item from {@code config/fbxskins/<model>/<model>.json}.
     */
    public record CatalogItem(
            String path,
            String label,
            String category,
            String kind,
            String group,
            boolean defaultOn,
            float defaultValue,
            float min,
            float max,
            String param,
            String pose,
            List<String> show,
            List<String> hide,
            List<String> forceHide,
            Map<String, Float> shapes,
            Map<String, String> swaps,
            Map<String, Float> setValues
    ) {
        public boolean isPreset() {
            return "preset".equalsIgnoreCase(kind);
        }

        public boolean isToggle() {
            return "toggle".equalsIgnoreCase(kind);
        }

        public boolean isSlider() {
            return "slider".equalsIgnoreCase(kind);
        }

        public boolean isPose() {
            return "pose".equalsIgnoreCase(kind);
        }

        public boolean isExpression() {
            if (!isToggle()) {
                return false;
            }
            String low = path.toLowerCase(Locale.ROOT);
            if (low.startsWith("expressions/") || low.startsWith("expression/")
                    || low.startsWith("face/") || low.startsWith("emotes/")) {
                return true;
            }
            return !shapes.isEmpty() && show.isEmpty() && hide.isEmpty() && swaps.isEmpty();
        }

        public boolean isMaterialSwap() {
            return isToggle() && !swaps.isEmpty();
        }

        public float defaultEffectiveValue() {
            if (isSlider()) {
                return clampRange(defaultValue, min, max);
            }
            return defaultOn ? 1.0f : 0.0f;
        }

        public JsonObject toJson(Float currentValue, Boolean active) {
            JsonObject o = new JsonObject();
            o.addProperty("path", path);
            o.addProperty("label", label);
            o.addProperty("category", category);
            o.addProperty("kind", kind);
            if (!group.isEmpty()) {
                o.addProperty("group", group);
            }
            if (isPreset()) {
                JsonObject sv = new JsonObject();
                for (Map.Entry<String, Float> e : setValues.entrySet()) {
                    sv.addProperty(e.getKey(), round4(e.getValue()));
                }
                o.add("setValues", sv);
                o.addProperty("targetCount", setValues.size());
                if (active != null) {
                    o.addProperty("active", active);
                }
            } else if (isSlider()) {
                o.addProperty("param", param);
                o.addProperty("min", round4(min));
                o.addProperty("max", round4(max));
                o.addProperty("defaultValue", round4(defaultValue));
                if (currentValue != null) {
                    o.addProperty("value", round4(currentValue));
                }
            } else if (isPose()) {
                o.addProperty("pose", pose);
            } else {
                o.addProperty("defaultOn", defaultOn);
                o.addProperty("isExpression", isExpression());
                o.addProperty("isMaterialSwap", isMaterialSwap());
                if (currentValue != null) {
                    o.addProperty("value", round4(currentValue));
                }
                if (active != null) {
                    o.addProperty("active", active);
                }
                if (!forceHide.isEmpty()) {
                    JsonArray fh = new JsonArray();
                    forceHide.forEach(fh::add);
                    o.add("forceHide", fh);
                }
            }
            return o;
        }
    }

    /**
     * Pure server-safe GoGoLoco pose metadata entry.
     */
    public record GoGoLocoPoseInfo(String id, String category, String label, float dropY) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            o.addProperty("category", category);
            o.addProperty("label", label);
            o.addProperty("dropY", round4(dropY));
            return o;
        }
    }

    /**
     * Complete GoGoLoco runtime state for a companion entity.
     */
    public record GoGoLocoState(String pose, float heightOffset, boolean poseLock, boolean autoStand) {
        public static final GoGoLocoState DEFAULT = new GoGoLocoState("", 0.0f, false, true);

        public GoGoLocoState {
            pose = CompanionProfile.normalizeFbxPose(pose);
            heightOffset = clampHeightOffset(heightOffset);
        }

        public static GoGoLocoState parseJson(String gogoJson, String fallbackPose) {
            String pose = CompanionProfile.normalizeFbxPose(fallbackPose);
            float height = 0.0f;
            boolean lock = false;
            boolean autoStand = true;
            if (gogoJson != null && !gogoJson.isBlank()) {
                try {
                    JsonElement el = JsonParser.parseString(gogoJson);
                    if (el.isJsonObject()) {
                        JsonObject o = el.getAsJsonObject();
                        if (o.has("pose") && o.get("pose").isJsonPrimitive() && pose.isEmpty()) {
                            pose = CompanionProfile.normalizeFbxPose(o.get("pose").getAsString());
                        }
                        if (o.has("heightOffset") && o.get("heightOffset").isJsonPrimitive()) {
                            height = o.get("heightOffset").getAsFloat();
                        } else if (o.has("height_offset") && o.get("height_offset").isJsonPrimitive()) {
                            height = o.get("height_offset").getAsFloat();
                        }
                        if (o.has("poseLock") && o.get("poseLock").isJsonPrimitive()) {
                            lock = o.get("poseLock").getAsBoolean();
                        } else if (o.has("pose_lock") && o.get("pose_lock").isJsonPrimitive()) {
                            lock = o.get("pose_lock").getAsBoolean();
                        }
                        if (o.has("autoStand") && o.get("autoStand").isJsonPrimitive()) {
                            autoStand = o.get("autoStand").getAsBoolean();
                        } else if (o.has("auto_stand") && o.get("auto_stand").isJsonPrimitive()) {
                            autoStand = o.get("auto_stand").getAsBoolean();
                        }
                    }
                } catch (Throwable ignored) {
                }
            }
            return new GoGoLocoState(pose, height, lock, autoStand);
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("pose", pose.isEmpty() ? "off" : pose);
            o.addProperty("heightOffset", round4(heightOffset));
            o.addProperty("poseLock", poseLock);
            o.addProperty("autoStand", autoStand);
            return o;
        }

        /** Compact JSON persisted in {@code DATA_FBX_GOGOLOCO_JSON}. */
        public String toStorageJson() {
            JsonObject o = new JsonObject();
            o.addProperty("heightOffset", round4(heightOffset));
            o.addProperty("poseLock", poseLock);
            o.addProperty("autoStand", autoStand);
            return o.toString();
        }
    }

    /** Result of atomically applying an Outfit Set preset onto current overrides. */
    public record PresetApplyResult(CatalogItem preset, Map<String, Float> mergedOverrides, Map<String, Float> appliedValues) {
    }

    /** Result of atomically applying a batch of toggle/slider/preset updates. */
    public record BatchApplyResult(
            Map<String, Float> mergedOverrides,
            Map<String, Float> applied,
            List<String> unresolved
    ) {
    }

    /**
     * Parsed, immutable catalog for one FBX avatar model.
     */
    public record ModelCatalog(
            String modelKey,
            Path sourceJson,
            List<CatalogItem> items,
            Map<String, Float> defaultMenuState,
            Map<String, List<String>> exclusiveGroups
    ) {
        public static ModelCatalog empty(String modelKey) {
            return new ModelCatalog(
                    modelKey == null ? "" : modelKey,
                    null,
                    List.of(),
                    Map.of(),
                    Map.of()
            );
        }

        public boolean isEmpty() {
            return items.isEmpty();
        }

        public List<CatalogItem> outfitSets() {
            return indexFor(this).outfitSets;
        }

        public List<CatalogItem> toggles() {
            return indexFor(this).toggles;
        }

        public List<CatalogItem> sliders() {
            return indexFor(this).sliders;
        }

        public List<CatalogItem> expressions() {
            return indexFor(this).expressions;
        }

        public List<CatalogItem> materialSwaps() {
            return indexFor(this).materialSwaps;
        }

        public List<CatalogItem> poseTriggers() {
            return indexFor(this).poseTriggers;
        }

        /**
         * Computes effective values for every non-preset toggle/slider in this catalog,
         * layering defaults -> JSON {@code menuState} -> {@code entityOverrides} and enforcing
         * exclusive radio groups (last active winner).
         */
        public Map<String, Float> computeEffectiveValues(Map<String, Float> entityOverrides) {
            if (entityOverrides == null || entityOverrides.isEmpty()) {
                return indexFor(this).defaultEffectiveValues;
            }
            return computeEffectiveValuesUncached(items, defaultMenuState, entityOverrides);
        }

        /**
         * Returns {@code true} iff {@code preset} has non-empty {@code setValues} and every target
         * path matches its effective value within tolerance.
         */
        public boolean isPresetActive(CatalogItem preset, Map<String, Float> effectiveValues) {
            if (preset == null || !preset.isPreset() || preset.setValues().isEmpty()) {
                return false;
            }
            for (Map.Entry<String, Float> e : preset.setValues().entrySet()) {
                String targetPath = e.getKey();
                float expected = e.getValue();
                Float actual = findCaseInsensitive(effectiveValues, targetPath);
                if (actual == null) {
                    return false;
                }
                if (Math.abs(actual - expected) > FLOAT_TOLERANCE) {
                    return false;
                }
            }
            return true;
        }

        /**
         * Detects the currently active Outfit Set ({@code kind: "preset"}), if any.
         */
        public Optional<String> detectActiveOutfitSet(Map<String, Float> entityOverrides) {
            List<CatalogItem> sets = outfitSets();
            if (sets.isEmpty()) {
                return Optional.empty();
            }
            Map<String, Float> effective = computeEffectiveValues(entityOverrides);
            for (CatalogItem preset : sets) {
                if (isPresetActive(preset, effective)) {
                    return Optional.of(preset.path());
                }
            }
            return Optional.empty();
        }

        /**
         * Detects the currently active facial expression toggle path, if any.
         */
        public Optional<String> detectActiveExpression(Map<String, Float> entityOverrides) {
            List<CatalogItem> exprs = expressions();
            if (exprs.isEmpty()) {
                return Optional.empty();
            }
            Map<String, Float> effective = computeEffectiveValues(entityOverrides);
            for (CatalogItem expr : exprs) {
                Float val = findCaseInsensitive(effective, expr.path());
                if (val != null && val > 0.5f) {
                    return Optional.of(expr.path());
                }
            }
            return Optional.empty();
        }

        /**
         * Finds an Outfit Set ({@code kind: "preset"}) via exact path, case-insensitive path,
         * leaf name, or bilingual fuzzy token matching.
         */
        public Optional<CatalogItem> findPreset(String query) {
            return indexFor(this).presetBucket.match(query);
        }

        /**
         * Finds any menu item (toggle, slider, preset, or pose) via exact/case-insensitive/fuzzy
         * Italian &amp; English matching.
         */
        public Optional<CatalogItem> findMenuItem(String query) {
            return indexFor(this).allBucket.match(query);
        }

        /**
         * Finds a toggle or slider (excluding presets/poses) via exact/fuzzy matching.
         */
        public Optional<CatalogItem> findToggleOrSlider(String query) {
            return indexFor(this).toggleOrSliderBucket.match(query);
        }

        /**
         * Finds a facial expression toggle via exact/fuzzy Italian &amp; English matching.
         */
        public Optional<CatalogItem> findExpression(String query) {
            return indexFor(this).expressionBucket.match(query);
        }

        /**
         * Atomically resolves an Outfit Set preset onto {@code currentOverrides}, enforcing
         * exclusive groups and slider bounds while NOT writing the preset path itself into
         * {@code mergedOverrides} so individual toggles remain editable afterward.
         */
        public Optional<PresetApplyResult> resolvePresetOverrides(
                String presetQuery,
                Map<String, Float> currentOverrides
        ) {
            Optional<CatalogItem> found = findPreset(presetQuery);
            if (found.isEmpty()) {
                return Optional.empty();
            }
            CatalogItem preset = found.get();
            Map<String, Float> working = new LinkedHashMap<>();
            if (currentOverrides != null) {
                working.putAll(currentOverrides);
            }
            Map<String, Float> applied = new LinkedHashMap<>();
            for (Map.Entry<String, Float> e : preset.setValues().entrySet()) {
                if (e.getKey() == null || e.getValue() == null || !Float.isFinite(e.getValue())) {
                    continue;
                }
                Optional<CatalogItem> target = findMenuItem(e.getKey());
                if (target.isPresent() && !target.get().isPreset()) {
                    CatalogItem t = target.get();
                    float v = applySingleToMap(working, t, e.getValue());
                    applied.put(t.path(), v);
                } else {
                    String clean = CompanionProfile.sanitizeMenuPath(e.getKey());
                    if (!clean.isEmpty()) {
                        float v = round4(Math.max(0.0f, Math.min(10.0f, e.getValue())));
                        working.put(clean, v);
                        applied.put(clean, v);
                    }
                }
            }
            return Optional.of(new PresetApplyResult(
                    preset,
                    Collections.unmodifiableMap(working),
                    Collections.unmodifiableMap(applied)
            ));
        }

        /**
         * Applies one toggle or slider override onto {@code currentOverrides}, clearing sibling
         * toggles in the same exclusive radio {@code group} when turning a toggle ON.
         */
        public Map<String, Float> applyOverrideWithGroups(
                Map<String, Float> currentOverrides,
                CatalogItem item,
                float rawValue
        ) {
            Map<String, Float> working = new LinkedHashMap<>();
            if (currentOverrides != null) {
                working.putAll(currentOverrides);
            }
            if (item != null && !item.isPreset()) {
                applySingleToMap(working, item, rawValue);
            }
            return Collections.unmodifiableMap(working);
        }

        /**
         * Applies a batch of toggle/slider/preset updates onto {@code currentOverrides} atomically,
         * resolving fuzzy item names, enforcing exclusive groups, and clamping sliders.
         */
        public BatchApplyResult applyBatchWithGroups(
                Map<String, Float> currentOverrides,
                Map<String, Float> rawUpdates
        ) {
            Map<String, Float> working = new LinkedHashMap<>();
            if (currentOverrides != null) {
                working.putAll(currentOverrides);
            }
            Map<String, Float> applied = new LinkedHashMap<>();
            List<String> unresolved = new ArrayList<>();
            if (rawUpdates != null) {
                for (Map.Entry<String, Float> e : rawUpdates.entrySet()) {
                    String key = e.getKey();
                    Float val = e.getValue();
                    if (key == null || key.isBlank() || val == null || !Float.isFinite(val)) {
                        if (key != null && !key.isBlank()) {
                            unresolved.add(key);
                        }
                        continue;
                    }
                    Optional<CatalogItem> matched = findMenuItem(key);
                    if (matched.isPresent()) {
                        CatalogItem item = matched.get();
                        if (item.isPreset()) {
                            if (val > 0.5f) {
                                Optional<PresetApplyResult> pr = resolvePresetOverrides(item.path(), working);
                                if (pr.isPresent()) {
                                    working.clear();
                                    working.putAll(pr.get().mergedOverrides());
                                    applied.putAll(pr.get().appliedValues());
                                }
                            }
                        } else if (!item.isPose()) {
                            float appliedVal = applySingleToMap(working, item, val);
                            applied.put(item.path(), appliedVal);
                        } else {
                            unresolved.add(key);
                        }
                    } else if (items.isEmpty()) {
                        // Catalog JSON unavailable on server: pass raw sanitized key through.
                        String clean = CompanionProfile.sanitizeMenuPath(key);
                        if (!clean.isEmpty()) {
                            float clamped = round4(Math.max(0.0f, Math.min(10.0f, val)));
                            working.put(clean, clamped);
                            applied.put(clean, clamped);
                        } else {
                            unresolved.add(key);
                        }
                    } else {
                        unresolved.add(key);
                    }
                }
            }
            return new BatchApplyResult(
                    Collections.unmodifiableMap(working),
                    Collections.unmodifiableMap(applied),
                    Collections.unmodifiableList(unresolved)
            );
        }

        private float applySingleToMap(Map<String, Float> working, CatalogItem item, float rawValue) {
            float applied;
            if (item.isSlider()) {
                applied = round4(clampRange(rawValue, item.min(), item.max()));
            } else {
                applied = rawValue > 0.5f ? 1.0f : 0.0f;
                if (applied > 0.5f && !item.group().isEmpty()) {
                    List<String> siblings = exclusiveGroups.getOrDefault(item.group(), List.of());
                    for (String sib : siblings) {
                        if (!sib.equals(item.path())) {
                            working.put(sib, 0.0f);
                        }
                    }
                }
            }
            working.put(item.path(), applied);
            return applied;
        }
    }

    // -------------------------------------------------------------------------
    // Complete GoGoLoco Pose Catalog (pure server-safe, ZERO dev.fbxskins.*)
    // -------------------------------------------------------------------------

    private static final List<GoGoLocoPoseInfo> GOGOLOCO_POSES = List.of(
            // Stand
            new GoGoLocoPoseInfo("off", "stand", "Off (Default Locomotion)", 0.0f),
            new GoGoLocoPoseInfo("stand_relaxed", "stand", "Stand Relaxed", 0.0f),
            new GoGoLocoPoseInfo("stand_hip", "stand", "Stand Hand on Hip", 0.0f),
            new GoGoLocoPoseInfo("stand_crossed", "stand", "Stand Arms Crossed", 0.0f),
            new GoGoLocoPoseInfo("stand_shy", "stand", "Stand Shy", 0.0f),
            new GoGoLocoPoseInfo("stand_behind", "stand", "Stand Hands Behind Back", 0.0f),
            new GoGoLocoPoseInfo("stand_peace", "stand", "Stand Peace Sign", 0.0f),
            // Sit
            new GoGoLocoPoseInfo("sit_floor", "sit", "Sit on Floor", 0.86f),
            new GoGoLocoPoseInfo("sit_crossed", "sit", "Sit Cross-Legged", 0.86f),
            new GoGoLocoPoseInfo("sit_knees", "sit", "Sit Knees Up", 0.86f),
            new GoGoLocoPoseInfo("sit_ledge", "sit", "Sit on Ledge", 0.48f),
            new GoGoLocoPoseInfo("sit_side", "sit", "Sit Sideways", 0.86f),
            new GoGoLocoPoseInfo("sit_w", "sit", "W-Sit", 0.86f),
            new GoGoLocoPoseInfo("sit_lounge", "sit", "Sit Lounge", 0.88f),
            // Crouch
            new GoGoLocoPoseInfo("crouch_low", "crouch", "Crouch Low", 0.48f),
            new GoGoLocoPoseInfo("kneel", "crouch", "Kneel", 0.46f),
            new GoGoLocoPoseInfo("one_knee", "crouch", "One Knee", 0.44f),
            new GoGoLocoPoseInfo("cat_crouch", "crouch", "Cat Crouch", 0.56f),
            // Lay
            new GoGoLocoPoseInfo("lay_back", "lay", "Lay on Back", 0.90f),
            new GoGoLocoPoseInfo("lay_side", "lay", "Lay on Side", 0.90f),
            new GoGoLocoPoseInfo("lay_stomach", "lay", "Lay on Stomach", 0.90f),
            new GoGoLocoPoseInfo("prone_elbows", "lay", "Prone on Elbows", 0.88f),
            new GoGoLocoPoseInfo("lay_starfish", "lay", "Lay Starfish", 0.90f),
            new GoGoLocoPoseInfo("lay_cozy", "lay", "Lay Cozy", 0.90f),
            // Float
            new GoGoLocoPoseInfo("float_zerog", "float", "Float Zero-G", -0.42f),
            new GoGoLocoPoseInfo("float_sit", "float", "Float Sitting", -0.36f),
            new GoGoLocoPoseInfo("float_meditate", "float", "Float Meditate", -0.46f),
            new GoGoLocoPoseInfo("float_fly", "float", "Float Flying", -0.50f),
            // Dance
            new GoGoLocoPoseInfo("dance_1", "dance", "Dance Groove", 0.0f),
            new GoGoLocoPoseInfo("dance_2", "dance", "Dance Bounce", 0.0f),
            new GoGoLocoPoseInfo("dance_wave", "dance", "Dance Wave", 0.0f),
            new GoGoLocoPoseInfo("dance_cute", "dance", "Dance Cute", 0.0f),
            new GoGoLocoPoseInfo("dance_stretch", "dance", "Dance Stretch", 0.0f),
            // AFK
            new GoGoLocoPoseInfo("afk_idle", "afk", "AFK Idle", 0.0f),
            new GoGoLocoPoseInfo("afk_sit", "afk", "AFK Sit", 0.86f),
            new GoGoLocoPoseInfo("afk_lay", "afk", "AFK Lay", 0.90f),
            new GoGoLocoPoseInfo("afk_float", "afk", "AFK Float", -0.38f)
    );

    private static final Map<String, GoGoLocoPoseInfo> POSES_BY_ID;
    private static final List<List<String>> GOGOLOCO_POSE_TOKENS;
    private static final String GOGOLOCO_PROMPT_FOOTER;
    private static final Map<String, List<String>> BILINGUAL_SYNONYMS;

    static {
        Map<String, GoGoLocoPoseInfo> byId = new LinkedHashMap<>();
        List<List<String>> poseTokens = new ArrayList<>(GOGOLOCO_POSES.size());
        Map<String, List<String>> posesByCat = new LinkedHashMap<>();
        for (GoGoLocoPoseInfo p : GOGOLOCO_POSES) {
            byId.put(p.id(), p);
            poseTokens.add(tokenize(p.id() + " " + p.label()));
            posesByCat.computeIfAbsent(p.category(), k -> new ArrayList<>()).add(p.id());
        }
        POSES_BY_ID = Collections.unmodifiableMap(byId);
        GOGOLOCO_POSE_TOKENS = Collections.unmodifiableList(poseTokens);
        StringBuilder footer = new StringBuilder(384);
        footer.append("GoGoLoco Poses by Category:\n");
        for (Map.Entry<String, List<String>> e : posesByCat.entrySet()) {
            footer.append("  - ").append(e.getKey()).append(": ")
                    .append(String.join(", ", e.getValue())).append('\n');
        }
        GOGOLOCO_PROMPT_FOOTER = footer.toString();

        Map<String, List<String>> syn = new LinkedHashMap<>();
        // Clothing & accessories (IT -> EN generic tokens)
        syn.put("tuta", List.of("suit", "catsuit", "bodysuit", "latex"));
        syn.put("catsuit", List.of("catsuit", "suit"));
        syn.put("latex", List.of("latex", "suit", "catsuit", "hood"));
        syn.put("maschera", List.of("mask", "hood", "visor"));
        syn.put("cappuccio", List.of("hood", "mask", "hoodie"));
        syn.put("benda", List.of("blinded", "blindfold", "hood"));
        syn.put("bendata", List.of("blinded", "hood"));
        syn.put("aperta", List.of("open"));
        syn.put("aperto", List.of("open"));
        syn.put("chiusa", List.of("blinded", "closed"));
        syn.put("chiuso", List.of("blinded", "closed"));
        syn.put("felpa", List.of("hoodie", "top", "sweater"));
        syn.put("maglietta", List.of("top", "shirt", "torn"));
        syn.put("maglia", List.of("top", "shirt", "torn"));
        syn.put("strappata", List.of("torn", "ripped"));
        syn.put("gonna", List.of("skirt", "bottoms"));
        syn.put("pantaloncini", List.of("shorts", "bottoms"));
        syn.put("pantaloni", List.of("sweats", "pants", "bottoms"));
        syn.put("tuta comoda", List.of("cozy", "sweats", "hoodie"));
        syn.put("calze", List.of("stockings", "socks"));
        syn.put("manicotti", List.of("warmers", "arm", "sleeves"));
        syn.put("scaldamuscoli", List.of("warmers", "arm"));
        syn.put("imbracatura", List.of("harness"));
        syn.put("collare", List.of("collar"));
        syn.put("lucchetto", List.of("padlock", "zipper", "locked"));
        syn.put("cerniera", List.of("zipper", "back"));
        syn.put("berretto", List.of("beanie", "hat"));
        syn.put("cappello", List.of("beanie", "hat"));
        syn.put("giarrettiera", List.of("garter"));
        syn.put("orecchini", List.of("earrings", "earring"));
        syn.put("piercing", List.of("piercings", "face"));
        syn.put("artigli", List.of("claws", "metal"));
        syn.put("bracciale", List.of("bracelet", "status"));
        syn.put("braccialetto", List.of("bracelet", "status"));
        // Body & anatomy
        syn.put("ali", List.of("wings", "wing"));
        syn.put("corna", List.of("horns", "horn"));
        syn.put("capelli", List.of("hair"));
        syn.put("cresta", List.of("mohawk", "hair"));
        syn.put("pelo", List.of("fluff", "fur"));
        syn.put("zanne", List.of("fangs"));
        syn.put("occhi", List.of("eyes", "eye"));
        syn.put("coda", List.of("tail"));
        syn.put("lucido", List.of("shiny", "gloss", "latex"));
        syn.put("lucida", List.of("shiny", "gloss", "latex"));
        // Colors & glow
        syn.put("glow", List.of("glow", "scales", "emission", "led"));
        syn.put("luce", List.of("glow", "emission", "led"));
        syn.put("luci", List.of("glow", "emission", "led"));
        syn.put("blu", List.of("blue", "glow"));
        syn.put("rosso", List.of("red", "glow"));
        syn.put("rossa", List.of("red", "glow"));
        syn.put("viola", List.of("purple", "violet", "glow"));
        syn.put("magenta", List.of("magenta", "pink", "glow"));
        syn.put("rosa", List.of("magenta", "pink", "glow"));
        syn.put("verde", List.of("green", "glow"));
        syn.put("ciano", List.of("cyan", "glow"));
        syn.put("oro", List.of("gold", "glow"));
        syn.put("bianco", List.of("white", "glow"));
        syn.put("bianca", List.of("white", "glow"));
        // Expressions
        syn.put("sorridi", List.of("smile", "happy"));
        syn.put("sorriso", List.of("smile", "happy"));
        syn.put("felice", List.of("smile", "happy"));
        syn.put("arrabbiata", List.of("angry", "mad"));
        syn.put("arrabbiato", List.of("angry", "mad"));
        syn.put("arrabbiati", List.of("angry", "mad"));
        syn.put("rabbia", List.of("angry"));
        syn.put("triste", List.of("sad"));
        syn.put("linguaccia", List.of("blep", "tongue"));
        syn.put("blep", List.of("blep"));
        syn.put("owo", List.of("owo"));
        syn.put("cuori", List.of("heart", "eyes"));
        syn.put("innamorata", List.of("heart", "eyes"));
        syn.put("occhiolino", List.of("wink", "blink"));
        syn.put("arrossisci", List.of("blush", "soft", "smile"));
        syn.put("sorpresa", List.of("surprised", "shock"));
        syn.put("sorpreso", List.of("surprised", "shock"));
        syn.put("ridi", List.of("laugh", "happy", "smile"));
        syn.put("risata", List.of("laugh", "happy"));
        syn.put("ghigno", List.of("smirk", "grin"));
        syn.put("broncio", List.of("pout"));
        syn.put("maliziosa", List.of("flirty", "smirk"));
        syn.put("flirt", List.of("flirty", "smirk"));
        BILINGUAL_SYNONYMS = Collections.unmodifiableMap(syn);
    }

    private FbxModelCatalogReader() {
    }

    // -------------------------------------------------------------------------
    // Public Loading & Caching API
    // -------------------------------------------------------------------------

    /**
     * Resolves the {@code <model>.json} settings path for {@code modelKey} under the active game
     * directory ({@code config/fbxskins/} first, then {@code fbxskins/}).
     */
    public static Optional<Path> resolveSettingsFile(String modelKey) {
        return resolveSettingsFile(resolveGameDir(), modelKey);
    }

    public static Optional<Path> resolveSettingsFile(Path gameDir, String modelKey) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm) || gameDir == null) {
            return Optional.empty();
        }
        ResolvedSettings resolved = resolveSettingsFileInternal(normalizeGameDir(gameDir), norm);
        return resolved == null ? Optional.empty() : Optional.of(resolved.path());
    }

    private static ResolvedSettings resolveSettingsFileInternal(Path normGameDir, String normModel) {
        Path cfgRoot = normGameDir.resolve("config").resolve("fbxskins").normalize();
        Optional<Path> inConfig = findSettingsInRoot(cfgRoot, normModel);
        if (inConfig.isPresent()) {
            return new ResolvedSettings(inConfig.get(), true);
        }
        Path libRoot = normGameDir.resolve("fbxskins").normalize();
        Optional<Path> inLib = findSettingsInRoot(libRoot, normModel);
        return inLib.map(path -> new ResolvedSettings(path, false)).orElse(null);
    }

    private static ResolvedSettings resolveZipArchiveInternal(Path normGameDir, String normModel) {
        Path cfgRoot = normGameDir.resolve("config").resolve("fbxskins").normalize();
        Path inConfig = findZipInRoot(cfgRoot, normModel);
        if (inConfig != null) {
            return new ResolvedSettings(inConfig, true);
        }
        Path libRoot = normGameDir.resolve("fbxskins").normalize();
        Path inLib = findZipInRoot(libRoot, normModel);
        return inLib != null ? new ResolvedSettings(inLib, false) : null;
    }

    private static Path findZipInRoot(Path root, String modelKey) {
        if (root == null || !Files.isDirectory(root)) {
            return null;
        }
        Path directZip = root.resolve(modelKey + ".zip").normalize();
        if (directZip.startsWith(root) && Files.isRegularFile(directZip)) {
            return directZip;
        }
        Path subDir = root.resolve(modelKey).normalize();
        if (subDir.startsWith(root) && Files.isDirectory(subDir)) {
            Path subZip = subDir.resolve(modelKey + ".zip").normalize();
            if (subZip.startsWith(subDir) && Files.isRegularFile(subZip)) {
                return subZip;
            }
        }
        return null;
    }

    private static boolean hasHigherPriorityConfigJson(Path normGameDir, String normModel) {
        Path cfgRoot = normGameDir.resolve("config").resolve("fbxskins").normalize();
        Path subJson = cfgRoot.resolve(normModel).resolve(normModel + ".json").normalize();
        if (subJson.startsWith(cfgRoot) && Files.isRegularFile(subJson)) {
            return true;
        }
        Path directJson = cfgRoot.resolve(normModel + ".json").normalize();
        return directJson.startsWith(cfgRoot) && Files.isRegularFile(directJson);
    }

    /**
     * Loads and caches the {@link ModelCatalog} for {@code modelKey} from disk (JSON or ZIP archive)
     * keyed by file {@code mtime + size}, falling back to the in-memory C2S synced catalog cache
     * when no disk catalog exists (e.g. dedicated servers).
     * Never throws; returns {@link ModelCatalog#empty(String)} if absent or unreadable.
     */
    public static ModelCatalog loadCatalog(String modelKey) {
        return loadCatalog(resolveGameDir(), modelKey);
    }

    public static ModelCatalog loadCatalog(Path gameDir, String modelKey) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
            return ModelCatalog.empty(norm);
        }
        if (gameDir == null) {
            return getSyncedCatalog(norm).orElseGet(() -> ModelCatalog.empty(norm));
        }
        Path normGameDir = normalizeGameDir(gameDir);
        ModelPathKey pathKey = new ModelPathKey(normGameDir, norm.toLowerCase(Locale.ROOT));

        // 1. Fast warm-cache hit: 1 single OS stat (BasicFileAttributes) -> zero directory walks,
        // zero ZIP opens, zero JSON re-parsing when file mtime + size are unchanged.
        CachedCatalog fast = MODEL_PATH_CACHE.get(pathKey);
        if (fast != null) {
            boolean overriddenByConfigJson = (!fast.fromConfigRoot() || fast.isZip())
                    && hasHigherPriorityConfigJson(normGameDir, norm);
            if (!overriddenByConfigJson) {
                try {
                    BasicFileAttributes attrs = Files.readAttributes(fast.path(), BasicFileAttributes.class);
                    if (attrs.isRegularFile()) {
                        long size = attrs.size();
                        FileTime mtime = attrs.lastModifiedTime();
                        if (size == fast.size() && mtime.equals(fast.mtime())) {
                            return !fast.catalog().isEmpty()
                                    ? fast.catalog()
                                    : getSyncedCatalog(norm).orElse(fast.catalog());
                        }
                        ModelCatalog reparsed = loadAndCacheResolvedFile(
                                pathKey, norm, fast.path(), fast.fromConfigRoot(), fast.isZip(), attrs);
                        if (reparsed != null) {
                            return !reparsed.isEmpty()
                                    ? reparsed
                                    : getSyncedCatalog(norm).orElse(reparsed);
                        }
                    }
                } catch (IOException | RuntimeException ignored) {
                    // File moved/deleted/unreadable -> evict and fall through to full resolution.
                }
            }
            MODEL_PATH_CACHE.remove(pathKey, fast);
            CACHE.remove(fast.path(), fast);
        }

        // 2. Full disk resolution: JSON settings first, then optional ZIP archive.
        ResolvedSettings resolved = resolveSettingsFileInternal(normGameDir, norm);
        boolean isZip = false;
        if (resolved == null) {
            resolved = resolveZipArchiveInternal(normGameDir, norm);
            isZip = resolved != null;
        }
        if (resolved == null) {
            return getSyncedCatalog(norm).orElseGet(() -> ModelCatalog.empty(norm));
        }
        try {
            BasicFileAttributes attrs = Files.readAttributes(resolved.path(), BasicFileAttributes.class);
            if (!attrs.isRegularFile()) {
                return getSyncedCatalog(norm).orElseGet(() -> ModelCatalog.empty(norm));
            }
            ModelCatalog loaded = loadAndCacheResolvedFile(
                    pathKey, norm, resolved.path(), resolved.fromConfigRoot(), isZip, attrs);
            if (loaded == null) {
                return getSyncedCatalog(norm).orElseGet(() -> ModelCatalog.empty(norm));
            }
            return !loaded.isEmpty() ? loaded : getSyncedCatalog(norm).orElse(loaded);
        } catch (IOException | RuntimeException ignored) {
            return getSyncedCatalog(norm).orElseGet(() -> ModelCatalog.empty(norm));
        }
    }

    private static ModelCatalog loadAndCacheResolvedFile(
            ModelPathKey pathKey,
            String normModel,
            Path file,
            boolean fromConfigRoot,
            boolean isZip,
            BasicFileAttributes attrs
    ) throws IOException {
        long size = attrs.size();
        long maxBytes = isZip ? MAX_ZIP_BYTES : MAX_JSON_BYTES;
        if (size <= 0 || size > maxBytes) {
            return null;
        }
        FileTime mtime = attrs.lastModifiedTime();
        CachedCatalog cached = CACHE.get(file);
        if (cached != null && cached.size() == size && mtime.equals(cached.mtime()) && cached.isZip() == isZip) {
            putModelPathCache(pathKey, cached);
            return cached.catalog();
        }
        String content = isZip
                ? readCatalogJsonFromZip(file, normModel)
                : Files.readString(file, StandardCharsets.UTF_8);
        DISK_PARSE_COUNT.incrementAndGet();
        ModelCatalog parsed = (content == null || content.isBlank())
                ? ModelCatalog.empty(normModel)
                : parseCatalog(normModel, content, file);
        CachedCatalog entry = new CachedCatalog(file, mtime, size, fromConfigRoot, isZip, parsed);
        putDiskCache(file, pathKey, entry);
        return parsed;
    }

    private static void putDiskCache(Path file, ModelPathKey pathKey, CachedCatalog entry) {
        if (CACHE.size() >= MAX_DISK_CACHE_ENTRIES && !CACHE.containsKey(file)) {
            CACHE.clear();
        }
        CACHE.put(file, entry);
        putModelPathCache(pathKey, entry);
    }

    private static void putModelPathCache(ModelPathKey pathKey, CachedCatalog entry) {
        if (MODEL_PATH_CACHE.size() >= MAX_DISK_CACHE_ENTRIES && !MODEL_PATH_CACHE.containsKey(pathKey)) {
            MODEL_PATH_CACHE.clear();
        }
        MODEL_PATH_CACHE.put(pathKey, entry);
    }

    private static String readCatalogJsonFromZip(Path zipPath, String normModel) throws IOException {
        String preferredName = normModel + ".json";
        try (ZipFile zf = new ZipFile(zipPath.toFile(), StandardCharsets.UTF_8)) {
            ZipEntry exactEntry = null;
            ZipEntry fallbackEntry = null;
            String fallbackName = null;
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                ZipEntry ze = entries.nextElement();
                if (ze.isDirectory()) {
                    continue;
                }
                String name = ze.getName();
                if (name == null || name.contains("..")) {
                    continue;
                }
                int slash = Math.max(name.lastIndexOf('/'), name.lastIndexOf('\\'));
                String base = slash >= 0 ? name.substring(slash + 1) : name;
                if (!base.regionMatches(true, Math.max(0, base.length() - 5), ".json", 0, 5)) {
                    continue;
                }
                if (base.equalsIgnoreCase(preferredName)) {
                    exactEntry = ze;
                    break;
                }
                String lowName = name.toLowerCase(Locale.ROOT);
                if (fallbackEntry == null || lowName.compareTo(fallbackName) < 0) {
                    fallbackEntry = ze;
                    fallbackName = lowName;
                }
            }
            ZipEntry chosen = exactEntry != null ? exactEntry : fallbackEntry;
            if (chosen == null) {
                return "";
            }
            long uncompressed = chosen.getSize();
            if (uncompressed > MAX_JSON_BYTES) {
                return "";
            }
            try (InputStream in = zf.getInputStream(chosen)) {
                ByteArrayOutputStream out = new ByteArrayOutputStream(
                        uncompressed > 0 ? (int) Math.min(uncompressed, 65536L) : 4096);
                byte[] buf = new byte[4096];
                int total = 0;
                int n;
                while ((n = in.read(buf)) != -1) {
                    total += n;
                    if (total > MAX_JSON_BYTES) {
                        return "";
                    }
                    out.write(buf, 0, n);
                }
                return out.toString(StandardCharsets.UTF_8);
            }
        }
    }

    private static Path normalizeGameDir(Path gameDir) {
        Path cached = cachedDefaultGameDir;
        if (gameDir == cached || gameDir == gameDirOverrideForTest) {
            return gameDir.isAbsolute() ? gameDir : gameDir.toAbsolutePath().normalize();
        }
        return gameDir.toAbsolutePath().normalize();
    }

    // -------------------------------------------------------------------------
    // C2S Synced Catalog Cache & Compact Wire Serialization (<= 32 KiB)
    // -------------------------------------------------------------------------

    /**
     * Builds a compact, sanitized JSON summary of {@code catalog} strictly bounded to
     * {@value #MAX_SYNCED_CATALOG_BYTES} UTF-8 bytes for C2S multiplayer sync.
     *
     * <p>Prioritizes Outfit Sets (presets), facial expressions, sliders, toggles/swaps, and poses
     * while stripping client-only mesh/blendshape/shader payloads.
     */
    public static String buildCompactSyncJson(ModelCatalog catalog) {
        if (catalog == null || catalog.isEmpty()) {
            return "";
        }
        String normModel = CompanionProfile.normalizeFbxModel(catalog.modelKey());
        if (normModel.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(normModel)) {
            return "";
        }

        List<CatalogItem> prioritized = new ArrayList<>(catalog.items().size());
        Set<String> seenPaths = new LinkedHashSet<>();
        addUniqueItems(prioritized, seenPaths, catalog.outfitSets());
        addUniqueItems(prioritized, seenPaths, catalog.expressions());
        addUniqueItems(prioritized, seenPaths, catalog.sliders());
        addUniqueItems(prioritized, seenPaths, catalog.toggles());
        addUniqueItems(prioritized, seenPaths, catalog.poseTriggers());

        JsonObject root = new JsonObject();
        root.addProperty("v", 1);
        root.addProperty("model", normModel);
        JsonArray menuArr = new JsonArray();
        root.add("menu", menuArr);

        int baseBytes = root.toString().getBytes(StandardCharsets.UTF_8).length;
        if (baseBytes > MAX_SYNCED_CATALOG_BYTES) {
            return "";
        }
        int runningBytes = baseBytes;

        int addedItems = 0;
        for (CatalogItem item : prioritized) {
            if (addedItems >= MAX_SYNCED_CATALOG_ITEMS) {
                break;
            }
            JsonObject compact = toCompactSyncItemJson(item);
            if (compact == null) {
                continue;
            }
            int entryBytes = compact.toString().getBytes(StandardCharsets.UTF_8).length + (addedItems > 0 ? 1 : 0);
            if (runningBytes + entryBytes > MAX_SYNCED_CATALOG_BYTES) {
                continue;
            }
            menuArr.add(compact);
            runningBytes += entryBytes;
            addedItems++;
        }

        if (menuArr.isEmpty()) {
            return "";
        }

        if (catalog.defaultMenuState() != null && !catalog.defaultMenuState().isEmpty()) {
            JsonObject stateObj = new JsonObject();
            int overhead = ",\"menuState\":{}".getBytes(StandardCharsets.UTF_8).length;
            if (runningBytes + overhead <= MAX_SYNCED_CATALOG_BYTES) {
                int stateBytes = runningBytes + overhead;
                int stateCount = 0;
                for (Map.Entry<String, Float> e : catalog.defaultMenuState().entrySet()) {
                    if (stateCount >= MAX_SYNCED_DEFAULT_MENU_ENTRIES) {
                        break;
                    }
                    String k = CompanionProfile.sanitizeMenuPath(e.getKey());
                    Float v = e.getValue();
                    if (k.isEmpty() || v == null || !Float.isFinite(v)) {
                        continue;
                    }
                    float clamped = round4(clampRange(v, -100.0f, 100.0f));
                    JsonObject probe = new JsonObject();
                    probe.addProperty(k, clamped);
                    String pStr = probe.toString();
                    int delta = pStr.substring(1, pStr.length() - 1).getBytes(StandardCharsets.UTF_8).length
                            + (stateCount > 0 ? 1 : 0);
                    if (stateBytes + delta > MAX_SYNCED_CATALOG_BYTES) {
                        break;
                    }
                    stateObj.addProperty(k, clamped);
                    stateBytes += delta;
                    stateCount++;
                }
                if (!stateObj.isEmpty()) {
                    root.add("menuState", stateObj);
                }
            }
        }

        String serialized = root.toString();
        if (serialized.getBytes(StandardCharsets.UTF_8).length > MAX_SYNCED_CATALOG_BYTES) {
            root.remove("menuState");
            serialized = root.toString();
            while (serialized.getBytes(StandardCharsets.UTF_8).length > MAX_SYNCED_CATALOG_BYTES
                    && !menuArr.isEmpty()) {
                menuArr.remove(menuArr.size() - 1);
                serialized = root.toString();
            }
            if (menuArr.isEmpty()) {
                return "";
            }
        }
        return serialized;
    }

    /**
     * Strictly validates, sanitizes, and parses a C2S synced catalog JSON blob.
     * Drops any oversized/malformed input or client-only rendering fields.
     */
    public static Optional<ModelCatalog> sanitizeAndParseSyncedCatalog(String modelKey, String rawCatalogJson) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
            return Optional.empty();
        }
        if (rawCatalogJson == null || rawCatalogJson.isBlank()) {
            return Optional.empty();
        }
        if (rawCatalogJson.getBytes(StandardCharsets.UTF_8).length > MAX_SYNCED_CATALOG_BYTES) {
            return Optional.empty();
        }
        try {
            JsonElement rootEl = JsonParser.parseString(rawCatalogJson);
            if (rootEl == null || !rootEl.isJsonObject()) {
                return Optional.empty();
            }
            JsonObject root = rootEl.getAsJsonObject();
            if (!root.has("menu") || !root.get("menu").isJsonArray()) {
                return Optional.empty();
            }

            Map<String, Float> defaultMenuState = new LinkedHashMap<>();
            if (root.has("menuState") && root.get("menuState").isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : root.getAsJsonObject("menuState").entrySet()) {
                    if (defaultMenuState.size() >= MAX_SYNCED_DEFAULT_MENU_ENTRIES) {
                        break;
                    }
                    String k = CompanionProfile.sanitizeMenuPath(e.getKey());
                    Float v = readFiniteFloat(e.getValue());
                    if (!k.isEmpty() && v != null) {
                        defaultMenuState.put(k, round4(clampRange(v, -100.0f, 100.0f)));
                    }
                }
            }

            List<CatalogItem> items = new ArrayList<>();
            Map<String, List<String>> groups = new LinkedHashMap<>();
            Set<String> seen = new LinkedHashSet<>();
            for (JsonElement el : root.getAsJsonArray("menu")) {
                if (items.size() >= MAX_SYNCED_CATALOG_ITEMS) {
                    break;
                }
                if (el == null || !el.isJsonObject()) {
                    continue;
                }
                CatalogItem item = parseSanitizedSyncedItem(el.getAsJsonObject());
                if (item == null || !seen.add(item.path().toLowerCase(Locale.ROOT))) {
                    continue;
                }
                items.add(item);
                if (item.isToggle() && !item.group().isEmpty()) {
                    groups.computeIfAbsent(item.group(), g -> new ArrayList<>()).add(item.path());
                }
            }

            if (items.isEmpty()) {
                return Optional.empty();
            }
            Map<String, List<String>> immutableGroups = new LinkedHashMap<>();
            for (Map.Entry<String, List<String>> e : groups.entrySet()) {
                immutableGroups.put(e.getKey(), Collections.unmodifiableList(e.getValue()));
            }
            return Optional.of(new ModelCatalog(
                    norm,
                    null,
                    Collections.unmodifiableList(items),
                    Collections.unmodifiableMap(defaultMenuState),
                    Collections.unmodifiableMap(immutableGroups)
            ));
        } catch (Throwable ignored) {
            return Optional.empty();
        }
    }

    /**
     * Validates and stores a C2S synced catalog in the server-side in-memory cache.
     * Evicts the oldest entry if the cache reaches {@value #MAX_SYNCED_CACHE_MODELS}.
     */
    public static boolean putSyncedCatalog(String modelKey, String compactCatalogJson, UUID uploaderUuid) {
        Optional<ModelCatalog> parsedOpt = sanitizeAndParseSyncedCatalog(modelKey, compactCatalogJson);
        if (parsedOpt.isEmpty()) {
            return false;
        }
        ModelCatalog parsed = parsedOpt.get();
        String cacheKey = parsed.modelKey().toLowerCase(Locale.ROOT);
        if (!SYNCED_CACHE.containsKey(cacheKey) && SYNCED_CACHE.size() >= MAX_SYNCED_CACHE_MODELS) {
            String oldestKey = null;
            long oldestTs = Long.MAX_VALUE;
            for (Map.Entry<String, SyncedCatalog> e : SYNCED_CACHE.entrySet()) {
                if (e.getValue().syncedAtMs() < oldestTs) {
                    oldestTs = e.getValue().syncedAtMs();
                    oldestKey = e.getKey();
                }
            }
            if (oldestKey != null) {
                SYNCED_CACHE.remove(oldestKey);
            }
        }
        SYNCED_CACHE.put(cacheKey, new SyncedCatalog(parsed.modelKey(), parsed, uploaderUuid, System.currentTimeMillis()));
        return true;
    }

    public static Optional<ModelCatalog> getSyncedCatalog(String modelKey) {
        return getSyncedCatalogEntry(modelKey).map(SyncedCatalog::catalog);
    }

    public static Optional<SyncedCatalog> getSyncedCatalogEntry(String modelKey) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
            return Optional.empty();
        }
        return Optional.ofNullable(SYNCED_CACHE.get(norm.toLowerCase(Locale.ROOT)));
    }

    public static boolean hasSyncedCatalog(String modelKey) {
        return getSyncedCatalogEntry(modelKey).isPresent();
    }

    /**
     * Convenience overload storing a C2S client-synced or test avatar catalog into {@link #SYNCED_CACHE}
     * and returning the parsed {@link ModelCatalog}.
     */
    public static ModelCatalog putSyncedCatalog(String modelKey, String compactCatalogJson) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)
                || compactCatalogJson == null || compactCatalogJson.isBlank()) {
            return ModelCatalog.empty(norm);
        }
        if (putSyncedCatalog(norm, compactCatalogJson, null)) {
            return getSyncedCatalog(norm).orElse(ModelCatalog.empty(norm));
        }
        // Fallback for full raw JSON in unit tests (compress to compact sync form first).
        ModelCatalog parsed = parseCatalog(norm, compactCatalogJson, null);
        if (!parsed.isEmpty()) {
            String compact = buildCompactSyncJson(parsed);
            if (!compact.isEmpty() && putSyncedCatalog(norm, compact, null)) {
                return getSyncedCatalog(norm).orElse(parsed);
            }
        }
        return ModelCatalog.empty(norm);
    }

    /**
     * Reports where {@link #loadCatalog(String)} resolves {@code modelKey} from:
     * {@code "disk"}, {@code "synced_c2s"}, or {@code "none"}.
     */
    public static String resolveCatalogSource(String modelKey) {
        return resolveCatalogSource(resolveGameDir(), modelKey);
    }

    public static String resolveCatalogSource(Path gameDir, String modelKey) {
        String norm = CompanionProfile.normalizeFbxModel(modelKey);
        if (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equalsIgnoreCase(norm)) {
            return "none";
        }
        if (gameDir != null) {
            Path normGameDir = normalizeGameDir(gameDir);
            if (resolveSettingsFileInternal(normGameDir, norm) != null
                    || resolveZipArchiveInternal(normGameDir, norm) != null) {
                return "disk";
            }
        }
        if (SYNCED_CACHE.containsKey(norm.toLowerCase(Locale.ROOT))) {
            return "synced_c2s";
        }
        return "none";
    }

    public static int syncedCatalogCount() {
        return SYNCED_CACHE.size();
    }

    public static void clearSyncedCatalogs() {
        SYNCED_CACHE.clear();
    }

    private static void addUniqueItems(List<CatalogItem> dst, Set<String> seen, List<CatalogItem> src) {
        for (CatalogItem item : src) {
            if (item != null && seen.add(item.path().toLowerCase(Locale.ROOT))) {
                dst.add(item);
            }
        }
    }

    private static JsonObject toCompactSyncItemJson(CatalogItem item) {
        String path = CompanionProfile.sanitizeMenuPath(item.path());
        if (path.isEmpty()) {
            return null;
        }
        JsonObject o = new JsonObject();
        o.addProperty("path", path);
        String kind = normalizeSyncKind(item.kind());
        if (!"toggle".equals(kind)) {
            o.addProperty("kind", kind);
        }
        String group = sanitizeShortToken(item.group(), 64);
        if (!group.isEmpty()) {
            o.addProperty("group", group);
        }
        if ("preset".equals(kind)) {
            JsonObject sv = new JsonObject();
            int count = 0;
            for (Map.Entry<String, Float> e : item.setValues().entrySet()) {
                if (count >= MAX_SYNCED_PRESET_TARGETS) {
                    break;
                }
                String k = CompanionProfile.sanitizeMenuPath(e.getKey());
                Float v = e.getValue();
                if (!k.isEmpty() && v != null && Float.isFinite(v)) {
                    sv.addProperty(k, round4(clampRange(v, 0.0f, 10.0f)));
                    count++;
                }
            }
            if (sv.isEmpty()) {
                return null;
            }
            o.add("setValues", sv);
        } else if ("slider".equals(kind)) {
            String param = sanitizeShortToken(item.param(), 64);
            if (!param.isEmpty()) {
                o.addProperty("param", param);
            }
            float lo = Math.min(item.min(), item.max());
            float hi = Math.max(item.min(), item.max());
            o.addProperty("min", round4(clampRange(lo, -100.0f, 100.0f)));
            o.addProperty("max", round4(clampRange(hi, -100.0f, 100.0f)));
            o.addProperty("defaultValue", round4(clampRange(item.defaultValue(), lo, hi)));
        } else if ("pose".equals(kind)) {
            String pose = CompanionProfile.normalizeFbxPose(item.pose());
            if (!pose.isEmpty()) {
                o.addProperty("pose", pose);
            }
        } else {
            if (item.defaultOn()) {
                o.addProperty("defaultOn", true);
            }
            if (item.isExpression()) {
                o.addProperty("expr", true);
            }
            if (item.isMaterialSwap()) {
                o.addProperty("swap", true);
            }
        }
        return o;
    }

    private static CatalogItem parseSanitizedSyncedItem(JsonObject obj) {
        String path = CompanionProfile.sanitizeMenuPath(readString(obj, "path", ""));
        if (path.isEmpty()) {
            return null;
        }
        String kind = normalizeSyncKind(readString(obj, "kind", "toggle"));
        int lastSlash = path.lastIndexOf('/');
        String label = lastSlash >= 0 ? path.substring(lastSlash + 1).trim() : path;
        String category = lastSlash >= 0 ? path.substring(0, lastSlash).trim() : "";

        String group = sanitizeShortToken(readString(obj, "group", ""), 64);
        boolean defaultOn = readBool(obj, "defaultOn", false);
        float min = round4(clampRange(readFloat(obj, "min", 0.0f), -100.0f, 100.0f));
        float max = round4(clampRange(readFloat(obj, "max", 1.0f), -100.0f, 100.0f));
        if (max < min) {
            float tmp = min;
            min = max;
            max = tmp;
        }
        float defaultValue = round4(clampRange(
                readFloat(obj, "defaultValue", defaultOn ? 1.0f : 0.0f), min, max));
        String param = sanitizeShortToken(readString(obj, "param", ""), 64);
        String pose = CompanionProfile.normalizeFbxPose(readString(obj, "pose", ""));

        Map<String, Float> setValues = Map.of();
        if ("preset".equals(kind) && obj.has("setValues") && obj.get("setValues").isJsonObject()) {
            Map<String, Float> sv = new LinkedHashMap<>();
            for (Map.Entry<String, JsonElement> e : obj.getAsJsonObject("setValues").entrySet()) {
                if (sv.size() >= MAX_SYNCED_PRESET_TARGETS) {
                    break;
                }
                String k = CompanionProfile.sanitizeMenuPath(e.getKey());
                Float v = readFiniteFloat(e.getValue());
                if (!k.isEmpty() && v != null) {
                    sv.put(k, round4(clampRange(v, 0.0f, 10.0f)));
                }
            }
            if (!sv.isEmpty()) {
                setValues = Collections.unmodifiableMap(sv);
            }
        }

        boolean isExprFlag = "toggle".equals(kind) && readBool(obj, "expr", false);
        boolean isSwapFlag = "toggle".equals(kind) && readBool(obj, "swap", false);
        Map<String, Float> shapes = (isExprFlag && !isSwapFlag) ? Map.of("_synced_expr", 1.0f) : Map.of();
        Map<String, String> swaps = isSwapFlag ? Map.of("_synced_swap", "1") : Map.of();

        return new CatalogItem(
                path, label, category, kind, group, defaultOn, defaultValue, min, max,
                param, pose, List.of(), List.of(), List.of(), shapes, swaps, setValues
        );
    }

    private static String normalizeSyncKind(String raw) {
        if (raw == null || raw.isBlank()) {
            return "toggle";
        }
        String low = raw.trim().toLowerCase(Locale.ROOT);
        return switch (low) {
            case "preset", "slider", "pose", "toggle" -> low;
            default -> "toggle";
        };
    }

    private static String sanitizeShortToken(String raw, int maxLen) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(Math.min(raw.length(), maxLen));
        for (int i = 0; i < raw.length() && sb.length() < maxLen; i++) {
            char ch = raw.charAt(i);
            if (!Character.isISOControl(ch)) {
                sb.append(ch);
            }
        }
        return sb.toString().trim();
    }

    /**
     * Pure in-memory JSON parser for {@code <model>.json} — ideal for unit testing without disk.
     */
    public static ModelCatalog parseCatalog(String modelKey, String jsonContent, Path sourcePath) {
        String safeKey = modelKey == null ? "" : modelKey.trim();
        if (jsonContent == null || jsonContent.isBlank()) {
            return new ModelCatalog(safeKey, sourcePath, List.of(), Map.of(), Map.of());
        }
        try {
            JsonElement rootEl = JsonParser.parseString(jsonContent);
            if (!rootEl.isJsonObject()) {
                return new ModelCatalog(safeKey, sourcePath, List.of(), Map.of(), Map.of());
            }
            JsonObject root = rootEl.getAsJsonObject();

            Map<String, Float> defaultMenuState = new LinkedHashMap<>();
            if (root.has("menuState") && root.get("menuState").isJsonObject()) {
                for (Map.Entry<String, JsonElement> e : root.getAsJsonObject("menuState").entrySet()) {
                    String k = CompanionProfile.sanitizeMenuPath(e.getKey());
                    Float v = readFiniteFloat(e.getValue());
                    if (!k.isEmpty() && v != null) {
                        defaultMenuState.put(k, v);
                    }
                }
            }

            List<CatalogItem> items = new ArrayList<>();
            Map<String, List<String>> groups = new LinkedHashMap<>();
            if (root.has("menu") && root.get("menu").isJsonArray()) {
                for (JsonElement el : root.getAsJsonArray("menu")) {
                    if (!el.isJsonObject()) {
                        continue;
                    }
                    CatalogItem item = parseMenuItem(el.getAsJsonObject());
                    if (item == null) {
                        continue;
                    }
                    items.add(item);
                    if (item.isToggle() && !item.group().isEmpty()) {
                        groups.computeIfAbsent(item.group(), g -> new ArrayList<>()).add(item.path());
                    }
                }
            }

            Map<String, List<String>> immutableGroups = new LinkedHashMap<>();
            for (Map.Entry<String, List<String>> e : groups.entrySet()) {
                immutableGroups.put(e.getKey(), Collections.unmodifiableList(e.getValue()));
            }
            return new ModelCatalog(
                    safeKey,
                    sourcePath,
                    Collections.unmodifiableList(items),
                    Collections.unmodifiableMap(defaultMenuState),
                    Collections.unmodifiableMap(immutableGroups)
            );
        } catch (Throwable ignored) {
            return new ModelCatalog(safeKey, sourcePath, List.of(), Map.of(), Map.of());
        }
    }

    // -------------------------------------------------------------------------
    // Structured JSON Builders (RPC & AI Context)
    // -------------------------------------------------------------------------

    /**
     * Builds the full structured JSON catalog for {@code companion.get_avatar_catalog} and
     * external AI consumers.
     */
    public static JsonObject buildCatalogJson(
            String modelKey,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState
    ) {
        return buildCatalogJson(loadCatalog(modelKey), currentOverrides, gogoState);
    }

    public static JsonObject buildCatalogJson(
            ModelCatalog catalog,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState
    ) {
        return buildCatalogJson(catalog, currentOverrides, gogoState, null);
    }

    public static JsonObject buildCatalogJson(
            ModelCatalog catalog,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState,
            PromptContextExtras extras
    ) {
        ModelCatalog safeCat = catalog != null ? catalog : ModelCatalog.empty("");
        Map<String, Float> safeOverrides = currentOverrides != null ? currentOverrides : Map.of();
        GoGoLocoState safeGoGo = gogoState != null ? gogoState : GoGoLocoState.DEFAULT;
        Map<String, Float> effective = safeCat.computeEffectiveValues(safeOverrides);
        String activeSet = safeCat.detectActiveOutfitSet(safeOverrides).orElse("");
        String activeExpr = safeCat.detectActiveExpression(safeOverrides).orElse("");

        JsonObject out = new JsonObject();
        out.addProperty("ok", true);
        out.addProperty("model", safeCat.modelKey());
        out.addProperty("catalogFound", !safeCat.isEmpty());
        out.addProperty("activeOutfitSet", activeSet);
        out.addProperty("activeExpression", activeExpr);
        if (extras != null) {
            if (!extras.catalogSource().isEmpty()) {
                out.addProperty("catalogSource", extras.catalogSource());
            }
            out.addProperty("autoEmotes", extras.autoEmotes());
            out.addProperty("autoIdlePose", extras.autoIdlePose());
            out.addProperty("idleDelaySec", extras.idleDelaySec());
            JsonArray favArr = new JsonArray();
            extras.favoriteOutfitSlots().forEach(favArr::add);
            out.add("favoriteOutfits", favArr);
        }

        JsonArray outfitSetsArr = new JsonArray();
        for (CatalogItem preset : safeCat.outfitSets()) {
            boolean active = safeCat.isPresetActive(preset, effective);
            outfitSetsArr.add(preset.toJson(null, active));
        }
        out.add("outfitSets", outfitSetsArr);

        JsonArray togglesArr = new JsonArray();
        JsonArray expressionsArr = new JsonArray();
        JsonArray swapsArr = new JsonArray();
        for (CatalogItem toggle : safeCat.toggles()) {
            float val = effective.getOrDefault(toggle.path(), toggle.defaultEffectiveValue());
            boolean active = val > 0.5f;
            JsonObject itemJson = toggle.toJson(val, active);
            togglesArr.add(itemJson);
            if (toggle.isExpression()) {
                expressionsArr.add(itemJson.deepCopy());
            }
            if (toggle.isMaterialSwap()) {
                swapsArr.add(itemJson.deepCopy());
            }
        }
        out.add("toggles", togglesArr);

        JsonArray slidersArr = new JsonArray();
        for (CatalogItem slider : safeCat.sliders()) {
            float val = effective.getOrDefault(slider.path(), slider.defaultEffectiveValue());
            slidersArr.add(slider.toJson(val, null));
        }
        out.add("sliders", slidersArr);
        out.add("expressions", expressionsArr);
        out.add("materialSwaps", swapsArr);

        JsonObject groupsObj = new JsonObject();
        for (Map.Entry<String, List<String>> g : safeCat.exclusiveGroups().entrySet()) {
            JsonArray arr = new JsonArray();
            g.getValue().forEach(arr::add);
            groupsObj.add(g.getKey(), arr);
        }
        out.add("groups", groupsObj);

        JsonObject overridesObj = new JsonObject();
        for (Map.Entry<String, Float> e : safeOverrides.entrySet()) {
            overridesObj.addProperty(e.getKey(), round4(e.getValue()));
        }
        out.add("currentOverrides", overridesObj);
        out.add("gogoloco", buildGoGoLocoCatalogJson(safeGoGo));
        out.addProperty("totalItems", safeCat.items().size());
        return out;
    }

    /**
     * Builds the GoGoLoco options + current state JSON for {@code companion.list_gogoloco}.
     */
    public static JsonObject buildGoGoLocoCatalogJson(GoGoLocoState currentState) {
        GoGoLocoState safe = currentState != null ? currentState : GoGoLocoState.DEFAULT;
        JsonObject out = new JsonObject();
        out.addProperty("ok", true);
        out.add("current", safe.toJson());

        JsonObject heightRange = new JsonObject();
        heightRange.addProperty("min", MIN_HEIGHT_OFFSET);
        heightRange.addProperty("max", MAX_HEIGHT_OFFSET);
        heightRange.addProperty("default", 0.0f);
        heightRange.addProperty("step", HEIGHT_OFFSET_STEP);
        out.add("heightOffsetRange", heightRange);

        JsonObject posesByCategory = new JsonObject();
        Map<String, JsonArray> catMap = new LinkedHashMap<>();
        JsonArray allArr = new JsonArray();
        for (GoGoLocoPoseInfo pose : GOGOLOCO_POSES) {
            allArr.add(pose.toJson());
            catMap.computeIfAbsent(pose.category(), c -> new JsonArray()).add(pose.id());
        }
        for (Map.Entry<String, JsonArray> e : catMap.entrySet()) {
            posesByCategory.add(e.getKey(), e.getValue());
        }
        out.add("posesByCategory", posesByCategory);
        out.add("poses", allArr);
        out.addProperty("poseCount", GOGOLOCO_POSES.size());
        return out;
    }

    // -------------------------------------------------------------------------
    // Live LLM Prompt Context Formatter
    // -------------------------------------------------------------------------

    /**
     * Formats a compact, token-efficient live avatar + GoGoLoco context block for injection into
     * the companion LLM's system prompt.
     */
    public static String buildPromptContextBlock(
            String modelKey,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState
    ) {
        return buildPromptContextBlock(loadCatalog(modelKey), currentOverrides, gogoState, null);
    }

    public static String buildPromptContextBlock(
            String modelKey,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState,
            PromptContextExtras extras
    ) {
        return buildPromptContextBlock(loadCatalog(modelKey), currentOverrides, gogoState, extras);
    }

    public static String buildPromptContextBlock(
            ModelCatalog catalog,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState
    ) {
        return buildPromptContextBlock(catalog, currentOverrides, gogoState, null);
    }

    public static String buildPromptContextBlock(
            ModelCatalog catalog,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState,
            PromptContextExtras extras
    ) {
        ModelCatalog safeCat = catalog != null ? catalog : ModelCatalog.empty("");
        Map<String, Float> safeOverrides = currentOverrides != null ? currentOverrides : Map.of();
        GoGoLocoState safeGoGo = gogoState != null ? gogoState : GoGoLocoState.DEFAULT;
        Map<String, Float> effective = safeCat.computeEffectiveValues(safeOverrides);
        String activeSet = safeCat.detectActiveOutfitSet(safeOverrides).orElse("custom/default");
        String activeExpr = safeCat.detectActiveExpression(safeOverrides).orElse("none");

        StringBuilder sb = new StringBuilder();
        sb.append("[LIVE 3D AVATAR & GOGOLOCO STATE]\n");
        sb.append("Active FBX Model: ")
                .append(safeCat.modelKey().isEmpty() ? "(default PNG skin)" : safeCat.modelKey());
        if (extras != null && !extras.catalogSource().isEmpty()) {
            sb.append(" [catalog: ").append(extras.catalogSource()).append(']');
        }
        sb.append('\n');

        if (extras != null) {
            sb.append("Auto-Emotes: autoEmotes=").append(extras.autoEmotes())
                    .append(", autoIdlePose=").append(extras.autoIdlePose())
                    .append(", idleDelaySec=").append(extras.idleDelaySec())
                    .append('\n');
            if (!extras.favoriteOutfitSlots().isEmpty()) {
                sb.append("Saved Favorite Outfits (use apply_favorite_outfit / save_favorite_outfit): ")
                        .append(String.join(", ", extras.favoriteOutfitSlots()))
                        .append('\n');
            } else {
                sb.append("Saved Favorite Outfits: (none saved yet; use save_favorite_outfit)\n");
            }
        }

        if (!safeCat.isEmpty()) {
            sb.append("Current Outfit Set: ").append(activeSet).append('\n');
            sb.append("Active Expression: ").append(activeExpr).append('\n');

            List<CatalogItem> sets = safeCat.outfitSets();
            if (!sets.isEmpty()) {
                sb.append("Available Outfit Sets (use apply_outfit_set): ");
                for (int i = 0; i < sets.size(); i++) {
                    if (i > 0) sb.append(", ");
                    CatalogItem s = sets.get(i);
                    sb.append('"').append(s.path()).append('"');
                    if (safeCat.isPresetActive(s, effective)) {
                        sb.append("[ACTIVE]");
                    }
                }
                sb.append('\n');
            }

            List<CatalogItem> allToggles = safeCat.toggles();
            Map<String, List<String>> byCat = null;
            for (int i = 0, n = allToggles.size(); i < n; i++) {
                CatalogItem t = allToggles.get(i);
                if (t.isExpression()) {
                    continue;
                }
                if (byCat == null) {
                    byCat = new LinkedHashMap<>();
                }
                float v = effective.getOrDefault(t.path(), t.defaultEffectiveValue());
                String entry = t.path() + (v > 0.5f ? "=ON" : "=OFF");
                byCat.computeIfAbsent(t.category().isEmpty() ? "General" : t.category(), k -> new ArrayList<>())
                        .add(entry);
            }
            if (byCat != null) {
                sb.append("Toggles & Material Swaps (use set_outfit / set_outfit_batch):\n");
                for (Map.Entry<String, List<String>> e : byCat.entrySet()) {
                    sb.append("  - ").append(e.getKey()).append(": ")
                            .append(String.join(", ", e.getValue())).append('\n');
                }
            }

            List<CatalogItem> sliders = safeCat.sliders();
            if (!sliders.isEmpty()) {
                sb.append("Sliders: ");
                for (int i = 0; i < sliders.size(); i++) {
                    if (i > 0) sb.append(", ");
                    CatalogItem sl = sliders.get(i);
                    float v = effective.getOrDefault(sl.path(), sl.defaultEffectiveValue());
                    sb.append(sl.path()).append('=')
                            .append(String.format(Locale.ROOT, "%.2f", v))
                            .append('[').append(String.format(Locale.ROOT, "%.1f..%.1f", sl.min(), sl.max())).append(']');
                }
                sb.append('\n');
            }

            List<CatalogItem> exprs = safeCat.expressions();
            if (!exprs.isEmpty()) {
                sb.append("Facial Expressions: ");
                for (int i = 0; i < exprs.size(); i++) {
                    if (i > 0) sb.append(", ");
                    CatalogItem ex = exprs.get(i);
                    float v = effective.getOrDefault(ex.path(), ex.defaultEffectiveValue());
                    sb.append(ex.path()).append('=').append(v > 0.5f ? "ON" : "OFF");
                }
                sb.append('\n');
            }
        }

        sb.append("GoGoLoco Current: pose=").append(safeGoGo.pose().isEmpty() ? "off" : safeGoGo.pose())
                .append(", heightOffset=").append(String.format(Locale.ROOT, "%.2f", safeGoGo.heightOffset()))
                .append(" (range ").append(MIN_HEIGHT_OFFSET).append("..").append(MAX_HEIGHT_OFFSET).append(")")
                .append(", poseLock=").append(safeGoGo.poseLock())
                .append(", autoStand=").append(safeGoGo.autoStand())
                .append('\n');
        sb.append(GOGOLOCO_PROMPT_FOOTER);
        return sb.toString();
    }

    // -------------------------------------------------------------------------
    // GoGoLoco Helpers & Bilingual Pose Resolution
    // -------------------------------------------------------------------------

    public static List<GoGoLocoPoseInfo> allGoGoLocoPoses() {
        return GOGOLOCO_POSES;
    }

    public static float clampHeightOffset(float raw) {
        if (!Float.isFinite(raw)) {
            return 0.0f;
        }
        float clamped = Math.max(MIN_HEIGHT_OFFSET, Math.min(MAX_HEIGHT_OFFSET, raw));
        return round4(clamped);
    }

    /**
     * Resolves a GoGoLoco pose id from an exact id, short English alias, or natural Italian/English
     * phrase. Returns {@code Optional.of("")} for explicit reset/stand-up ({@code "off"},
     * {@code "alzati"}, {@code "stand up"}), {@code Optional.of(poseId)} for a valid pose, or
     * {@code Optional.empty()} if unrecognized.
     */
    public static Optional<String> resolveGoGoLocoPose(String query) {
        if (query == null || query.isBlank()) {
            return Optional.empty();
        }
        String trimmed = query.trim().toLowerCase(Locale.ROOT);
        String slug = trimmed.replace(' ', '_').replace('-', '_');

        // Explicit reset / off
        if (slug.equals("off") || slug.equals("none") || slug.equals("reset") || slug.equals("clear")
                || trimmed.contains("alzati") || trimmed.contains("in piedi")
                || trimmed.contains("stand up") || trimmed.contains("get up")
                || trimmed.contains("togli la posa") || trimmed.contains("reset posa")
                || trimmed.contains("reset pose") || trimmed.contains("clear pose")) {
            return Optional.of("");
        }

        // Exact id match
        if (POSES_BY_ID.containsKey(slug)) {
            return Optional.of("off".equals(slug) ? "" : slug);
        }

        // Short canonical aliases
        switch (slug) {
            case "stand", "pose", "posa" -> { return Optional.of("stand_hip"); }
            case "sit", "siediti", "seduta", "seduto" -> { return Optional.of("sit_floor"); }
            case "crouch", "accovacciati" -> { return Optional.of("crouch_low"); }
            case "lay", "lie", "sdraiati", "sdraiata" -> { return Optional.of("lay_back"); }
            case "float", "fluttua", "levita" -> { return Optional.of("float_zerog"); }
            case "fly", "vola" -> { return Optional.of("float_fly"); }
            case "dance", "balla", "danza" -> { return Optional.of("dance_1"); }
            case "afk" -> { return Optional.of("afk_sit"); }
            default -> { }
        }

        // Natural Italian + English phrase matching (more specific phrases first)
        if (containsAny(trimmed, "gambe incrociate", "cross-legged", "cross legged", "incrociate")) {
            return Optional.of("sit_crossed");
        }
        if (containsAny(trimmed, "siediti sul bordo", "sul bordo", "ledge")) {
            return Optional.of("sit_ledge");
        }
        if (containsAny(trimmed, "ginocchia al petto", "knees up", "sit knees")) {
            return Optional.of("sit_knees");
        }
        if (containsAny(trimmed, "w-sit", "w sit", "siediti a w")) {
            return Optional.of("sit_w");
        }
        if (containsAny(trimmed, "lounge", "rilassata seduta", "siediti comoda")) {
            return Optional.of("sit_lounge");
        }
        if (containsAny(trimmed, "siediti di lato", "sit side", "sideways sit")) {
            return Optional.of("sit_side");
        }
        if (containsAny(trimmed, "siediti", "seduta", "seduto", "sit floor", "sit down", "on the floor", "sul pavimento", "a terra")) {
            return Optional.of("sit_floor");
        }
        if (containsAny(trimmed, "un ginocchio", "one knee")) {
            return Optional.of("one_knee");
        }
        if (containsAny(trimmed, "inginocchiati", "in ginocchio", "kneel", "kneeling")) {
            return Optional.of("kneel");
        }
        if (containsAny(trimmed, "gatto", "cat crouch")) {
            return Optional.of("cat_crouch");
        }
        if (containsAny(trimmed, "accovacciati", "abbassati", "crouch")) {
            return Optional.of("crouch_low");
        }
        if (containsAny(trimmed, "stella marina", "starfish")) {
            return Optional.of("lay_starfish");
        }
        if (containsAny(trimmed, "pancia in giù", "pancia in giu", "stomach", "prone")) {
            return Optional.of(trimmed.contains("gomiti") || trimmed.contains("elbow") ? "prone_elbows" : "lay_stomach");
        }
        if (containsAny(trimmed, "di fianco", "su un fianco", "lay side", "on your side")) {
            return Optional.of("lay_side");
        }
        if (containsAny(trimmed, "comoda", "accoccolata", "cozy")) {
            return Optional.of("lay_cozy");
        }
        if (containsAny(trimmed, "sdraiati", "sdraiata", "stenditi", "lay down", "lie down", "lay back")) {
            return Optional.of("lay_back");
        }
        if (containsAny(trimmed, "medita", "meditate", "meditazione")) {
            return Optional.of("float_meditate");
        }
        if (containsAny(trimmed, "vola", "volo", "fly", "flying")) {
            return Optional.of("float_fly");
        }
        if (containsAny(trimmed, "fluttua seduta", "float sit")) {
            return Optional.of("float_sit");
        }
        if (containsAny(trimmed, "fluttua", "levita", "zero g", "zero-g", "float", "hover")) {
            return Optional.of("float_zerog");
        }
        if (containsAny(trimmed, "onda", "wave")) {
            return Optional.of("dance_wave");
        }
        if (containsAny(trimmed, "stretching", "stiracchiati", "stretch")) {
            return Optional.of("dance_stretch");
        }
        if (containsAny(trimmed, "ballo carino", "dance cute", "cute dance")) {
            return Optional.of("dance_cute");
        }
        if (containsAny(trimmed, "balla", "danza", "dance")) {
            return Optional.of("dance_1");
        }
        if (containsAny(trimmed, "braccia incrociate", "arms crossed", "crossed arms")) {
            return Optional.of("stand_crossed");
        }
        if (containsAny(trimmed, "segno della pace", "peace", "vittoria")) {
            return Optional.of("stand_peace");
        }
        if (containsAny(trimmed, "timida", "shy")) {
            return Optional.of("stand_shy");
        }
        if (containsAny(trimmed, "mani dietro", "behind back")) {
            return Optional.of("stand_behind");
        }
        if (containsAny(trimmed, "rilassata", "relaxed")) {
            return Optional.of("stand_relaxed");
        }
        if (containsAny(trimmed, "fai una posa", "metti in posa", "strike a pose", "do a pose", "hand on hip", "mano sul fianco")) {
            return Optional.of("stand_hip");
        }
        if (trimmed.contains("afk")) {
            if (trimmed.contains("float") || trimmed.contains("fluttua")) {
                return Optional.of("afk_float");
            }
            if (trimmed.contains("lay") || trimmed.contains("sdrai")) {
                return Optional.of("afk_lay");
            }
            if (trimmed.contains("idle") || trimmed.contains("in piedi")) {
                return Optional.of("afk_idle");
            }
            return Optional.of("afk_sit");
        }
        if (containsAny(trimmed, "dormi", "sonno", "sleep")) {
            return Optional.of("afk_lay");
        }

        // Token score fallback against pre-tokenized catalog pose ids and labels
        List<String> qTokens = tokenize(trimmed);
        GoGoLocoPoseInfo best = null;
        int bestScore = 0;
        for (int i = 0, n = GOGOLOCO_POSES.size(); i < n; i++) {
            GoGoLocoPoseInfo pose = GOGOLOCO_POSES.get(i);
            if ("off".equals(pose.id())) {
                continue;
            }
            int score = scoreTokens(qTokens, GOGOLOCO_POSE_TOKENS.get(i));
            if (score > bestScore) {
                bestScore = score;
                best = pose;
            }
        }
        return bestScore >= 2 && best != null ? Optional.of(best.id()) : Optional.empty();
    }

    // -------------------------------------------------------------------------
    // Bilingual Token Expansion for Catalog Items
    // -------------------------------------------------------------------------

    private static Set<String> expandBilingualTokens(String query) {
        String lower = query.toLowerCase(Locale.ROOT);
        Set<String> out = new LinkedHashSet<>();
        for (String tok : tokenize(lower)) {
            if (isFillerWord(tok)) {
                continue;
            }
            out.add(tok);
            List<String> syns = BILINGUAL_SYNONYMS.get(tok);
            if (syns != null) {
                out.addAll(syns);
            }
        }
        for (Map.Entry<String, List<String>> e : BILINGUAL_SYNONYMS.entrySet()) {
            if (e.getKey().contains(" ") && lower.contains(e.getKey())) {
                out.addAll(e.getValue());
            }
        }
        return out;
    }

    private static final Set<String> FILLER_WORDS = Set.of(
            "il", "lo", "la", "le", "li", "gli", "un", "una", "uno", "di", "del", "della",
            "dei", "degli", "delle", "in", "con", "su", "sul", "sulla", "al", "alla", "per",
            "the", "a", "an", "to", "of", "on", "off", "my", "your", "please", "favore"
    );

    private static boolean isFillerWord(String tok) {
        return tok.length() <= 1 || FILLER_WORDS.contains(tok);
    }

    // -------------------------------------------------------------------------
    // Internal JSON & Path Parsing
    // -------------------------------------------------------------------------

    private static CatalogItem parseMenuItem(JsonObject obj) {
        String path = CompanionProfile.sanitizeMenuPath(readString(obj, "path", ""));
        if (path.isEmpty()) {
            return null;
        }
        String kind = readString(obj, "kind", "toggle").trim().toLowerCase(Locale.ROOT);
        if (kind.isEmpty()) {
            kind = "toggle";
        }
        int lastSlash = path.lastIndexOf('/');
        String label = lastSlash >= 0 ? path.substring(lastSlash + 1).trim() : path;
        String category = lastSlash >= 0 ? path.substring(0, lastSlash).trim() : "";

        String group = readString(obj, "group", "").trim();
        boolean defaultOn = readBool(obj, "defaultOn", false);
        float min = readFloat(obj, "min", 0.0f);
        float max = readFloat(obj, "max", 1.0f);
        float defaultValue = readFloat(obj, "defaultValue", defaultOn ? 1.0f : 0.0f);
        String param = readString(obj, "param", "").trim();
        String pose = readString(obj, "pose", "").trim();

        List<String> show = readStringList(obj, "show");
        List<String> hide = readStringList(obj, "hide");
        List<String> forceHide = readStringList(obj, "forceHide");
        Map<String, Float> shapes = readFloatMap(obj, "shapes");
        Map<String, String> swaps = readStringMap(obj, "swaps");
        Map<String, Float> setValues = readFloatMap(obj, "setValues");
        if ("toggle".equals(kind)) {
            if (shapes.isEmpty() && readBool(obj, "expr", false) && swaps.isEmpty()) {
                shapes = Map.of("_synced_expr", 1.0f);
            }
            if (swaps.isEmpty() && readBool(obj, "swap", false)) {
                swaps = Map.of("_synced_swap", "1");
            }
        }

        return new CatalogItem(
                path, label, category, kind, group, defaultOn, defaultValue, min, max,
                param, pose, show, hide, forceHide, shapes, swaps, setValues
        );
    }

    private static Optional<Path> findSettingsInRoot(Path root, String modelKey) {
        if (root == null || !Files.isDirectory(root)) {
            return Optional.empty();
        }
        // 1. <root>/<modelKey>/<modelKey>.json
        Path subDir = root.resolve(modelKey).normalize();
        if (subDir.startsWith(root) && Files.isDirectory(subDir)) {
            Path directInSub = subDir.resolve(modelKey + ".json").normalize();
            if (directInSub.startsWith(subDir) && Files.isRegularFile(directInSub)) {
                return Optional.of(directInSub);
            }
            Optional<Path> anyJson = findFirstJsonInDir(subDir);
            if (anyJson.isPresent()) {
                return anyJson;
            }
        }
        // 2. <root>/<modelKey>.json
        Path directFile = root.resolve(modelKey + ".json").normalize();
        if (directFile.startsWith(root) && Files.isRegularFile(directFile)) {
            return Optional.of(directFile);
        }
        // 3. Case-insensitive scan of immediate subdirectories & json files
        try (Stream<Path> entries = Files.list(root)) {
            List<Path> sorted = entries.sorted(Comparator.comparing(p -> p.getFileName().toString().toLowerCase(Locale.ROOT)))
                    .toList();
            for (Path entry : sorted) {
                String name = entry.getFileName().toString();
                if (Files.isDirectory(entry) && name.equalsIgnoreCase(modelKey)) {
                    Path exact = entry.resolve(name + ".json");
                    if (Files.isRegularFile(exact)) {
                        return Optional.of(exact);
                    }
                    Optional<Path> anyJson = findFirstJsonInDir(entry);
                    if (anyJson.isPresent()) {
                        return anyJson;
                    }
                } else if (Files.isRegularFile(entry) && name.equalsIgnoreCase(modelKey + ".json")) {
                    return Optional.of(entry);
                }
            }
        } catch (IOException | RuntimeException ignored) {
        }
        return Optional.empty();
    }

    private static Optional<Path> findFirstJsonInDir(Path dir) {
        try (Stream<Path> inner = Files.list(dir)) {
            return inner.filter(p -> Files.isRegularFile(p)
                            && p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".json"))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString().toLowerCase(Locale.ROOT)))
                    .findFirst();
        } catch (IOException | RuntimeException ignored) {
            return Optional.empty();
        }
    }

    private static Path resolveGameDir() {
        Path override = gameDirOverrideForTest;
        if (override != null) {
            return override;
        }
        Path cached = cachedDefaultGameDir;
        if (cached != null) {
            return cached;
        }
        Path resolved = resolveDefaultGameDirOnce();
        cachedDefaultGameDir = resolved;
        return resolved;
    }

    private static Path resolveDefaultGameDirOnce() {
        try {
            Class<?> fmlPaths = Class.forName("net.neoforged.fml.loading.FMLPaths");
            Object gp = fmlPaths.getField("GAMEDIR").get(null);
            Method getM = gp.getClass().getMethod("get");
            Object res = getM.invoke(gp);
            if (res instanceof Path p) {
                return p.toAbsolutePath().normalize();
            }
        } catch (Throwable ignored) {
        }
        return Path.of(".").toAbsolutePath().normalize();
    }

    private static Float findCaseInsensitive(Map<String, Float> map, String key) {
        if (map == null || key == null) {
            return null;
        }
        Float exact = map.get(key);
        if (exact != null) {
            return exact;
        }
        for (Map.Entry<String, Float> e : map.entrySet()) {
            if (e.getKey() != null && e.getKey().equalsIgnoreCase(key)) {
                return e.getValue();
            }
        }
        return null;
    }

    private static String readString(JsonObject o, String key, String def) {
        if (o != null && o.has(key) && o.get(key).isJsonPrimitive()) {
            try {
                String s = o.get(key).getAsString();
                return s != null ? s : def;
            } catch (Throwable ignored) {
            }
        }
        return def;
    }

    private static boolean readBool(JsonObject o, String key, boolean def) {
        if (o != null && o.has(key) && o.get(key).isJsonPrimitive()) {
            try {
                return o.get(key).getAsBoolean();
            } catch (Throwable ignored) {
            }
        }
        return def;
    }

    private static float readFloat(JsonObject o, String key, float def) {
        if (o != null && o.has(key)) {
            Float v = readFiniteFloat(o.get(key));
            if (v != null) {
                return v;
            }
        }
        return def;
    }

    private static Float readFiniteFloat(JsonElement el) {
        if (el == null || !el.isJsonPrimitive()) {
            return null;
        }
        JsonPrimitive prim = el.getAsJsonPrimitive();
        try {
            if (prim.isBoolean()) {
                return prim.getAsBoolean() ? 1.0f : 0.0f;
            }
            if (prim.isNumber()) {
                float v = prim.getAsFloat();
                return Float.isFinite(v) ? v : null;
            }
            if (prim.isString()) {
                return CompanionProfile.parseOutfitValue(prim.getAsString()).orElse(null);
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static List<String> readStringList(JsonObject o, String key) {
        if (o == null || !o.has(key) || !o.get(key).isJsonArray()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : o.getAsJsonArray(key)) {
            if (el.isJsonPrimitive()) {
                String s = el.getAsString();
                if (s != null && !s.isBlank()) {
                    out.add(s.trim());
                }
            }
        }
        return out.isEmpty() ? List.of() : Collections.unmodifiableList(out);
    }

    private static Map<String, Float> readFloatMap(JsonObject o, String key) {
        if (o == null || !o.has(key) || !o.get(key).isJsonObject()) {
            return Map.of();
        }
        Map<String, Float> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> e : o.getAsJsonObject(key).entrySet()) {
            String k = CompanionProfile.sanitizeMenuPath(e.getKey());
            Float v = readFiniteFloat(e.getValue());
            if (!k.isEmpty() && v != null) {
                out.put(k, v);
            }
        }
        return out.isEmpty() ? Map.of() : Collections.unmodifiableMap(out);
    }

    private static Map<String, String> readStringMap(JsonObject o, String key) {
        if (o == null || !o.has(key) || !o.get(key).isJsonObject()) {
            return Map.of();
        }
        Map<String, String> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> e : o.getAsJsonObject(key).entrySet()) {
            if (e.getKey() != null && !e.getKey().isBlank() && e.getValue().isJsonPrimitive()) {
                String v = e.getValue().getAsString();
                if (v != null && !v.isBlank()) {
                    out.put(e.getKey().trim(), v.trim());
                }
            }
        }
        return out.isEmpty() ? Map.of() : Collections.unmodifiableMap(out);
    }

    private static float clampRange(float val, float min, float max) {
        float lo = Math.min(min, max);
        float hi = Math.max(min, max);
        if (!Float.isFinite(val)) {
            return lo;
        }
        return Math.max(lo, Math.min(hi, val));
    }

    private static float round4(float val) {
        if (!Float.isFinite(val)) {
            return 0.0f;
        }
        float r = Math.round(val * 10_000.0f) / 10_000.0f;
        return r == -0.0f ? 0.0f : r;
    }

    private static String normalizeAlphaNum(String raw) {
        if (raw == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(raw.length());
        for (int i = 0; i < raw.length(); i++) {
            char ch = Character.toLowerCase(raw.charAt(i));
            if (Character.isLetterOrDigit(ch)) {
                sb.append(ch);
            }
        }
        return sb.toString();
    }

    private static List<String> tokenize(String raw) {
        if (raw == null || isBlankFast(raw)) {
            return List.of();
        }
        int len = raw.length();
        List<String> out = new ArrayList<>(4);
        StringBuilder tok = null;
        for (int i = 0; i < len; ) {
            int cp = raw.codePointAt(i);
            int charCount = Character.charCount(cp);
            if (Character.isLetterOrDigit(cp)) {
                if (tok == null) {
                    tok = new StringBuilder(16);
                }
                int low = Character.toLowerCase(cp);
                if (low <= 0xFFFF) {
                    tok.append((char) low);
                } else {
                    tok.appendCodePoint(low);
                }
            } else if (tok != null && tok.length() > 0) {
                out.add(tok.toString());
                tok.setLength(0);
            }
            i += charCount;
        }
        if (tok != null && tok.length() > 0) {
            out.add(tok.toString());
        }
        return out.isEmpty() ? List.of() : Collections.unmodifiableList(out);
    }

    private static boolean isBlankFast(String s) {
        int len = s.length();
        for (int i = 0; i < len; i++) {
            if (!Character.isWhitespace(s.charAt(i))) {
                return false;
            }
        }
        return true;
    }

    private static String trimFast(String s) {
        int len = s.length();
        if (len == 0) {
            return s;
        }
        if (s.charAt(0) > ' ' && s.charAt(len - 1) > ' ') {
            return s;
        }
        return s.trim();
    }

    private static int scoreTokens(List<String> a, List<String> b) {
        int score = 0;
        for (String ta : a) {
            for (String tb : b) {
                if (ta.equals(tb)) {
                    score += 2;
                } else if (ta.length() >= 3 && tb.length() >= 3 && (ta.startsWith(tb) || tb.startsWith(ta))) {
                    score += 1;
                }
            }
        }
        return score;
    }

    private static boolean containsAny(String haystack, String... needles) {
        for (String n : needles) {
            if (haystack.contains(n)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Test Hooks
    // -------------------------------------------------------------------------

    public static void setGameDirOverrideForTest(Path dir) {
        gameDirOverrideForTest = (dir == null) ? null : dir.toAbsolutePath().normalize();
        CACHE.clear();
        MODEL_PATH_CACHE.clear();
        clearIndexCache();
        DISK_PARSE_COUNT.set(0L);
    }

    public static void clearCacheForTest() {
        CACHE.clear();
        MODEL_PATH_CACHE.clear();
        SYNCED_CACHE.clear();
        clearIndexCache();
        DISK_PARSE_COUNT.set(0L);
    }

    public static long getDiskParseCountForTest() {
        return DISK_PARSE_COUNT.get();
    }

    private static void clearIndexCache() {
        for (int i = 0; i < INDEX_CACHE_SIZE; i++) {
            INDEX_CACHE.setRelease(i, null);
        }
    }
}
