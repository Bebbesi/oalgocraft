package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Stream;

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
    private static final float FLOAT_TOLERANCE = 0.02f;
    private static final int MAX_JSON_BYTES = 4 * 1024 * 1024;

    private static final ConcurrentHashMap<Path, CachedCatalog> CACHE = new ConcurrentHashMap<>();
    private static volatile Path gameDirOverrideForTest = null;

    private record CachedCatalog(Path path, FileTime mtime, long size, ModelCatalog catalog) {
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
            return items.stream().filter(CatalogItem::isPreset).toList();
        }

        public List<CatalogItem> toggles() {
            return items.stream().filter(CatalogItem::isToggle).toList();
        }

        public List<CatalogItem> sliders() {
            return items.stream().filter(CatalogItem::isSlider).toList();
        }

        public List<CatalogItem> expressions() {
            return items.stream().filter(CatalogItem::isExpression).toList();
        }

        public List<CatalogItem> materialSwaps() {
            return items.stream().filter(CatalogItem::isMaterialSwap).toList();
        }

        public List<CatalogItem> poseTriggers() {
            return items.stream().filter(CatalogItem::isPose).toList();
        }

        /**
         * Computes effective values for every non-preset toggle/slider in this catalog,
         * layering defaults -> JSON {@code menuState} -> {@code entityOverrides} and enforcing
         * exclusive radio groups (last active winner).
         */
        public Map<String, Float> computeEffectiveValues(Map<String, Float> entityOverrides) {
            Map<String, Float> merged = new LinkedHashMap<>();
            if (defaultMenuState != null) {
                merged.putAll(defaultMenuState);
            }
            if (entityOverrides != null) {
                for (Map.Entry<String, Float> e : entityOverrides.entrySet()) {
                    if (e.getKey() != null && e.getValue() != null && Float.isFinite(e.getValue())) {
                        merged.put(e.getKey(), e.getValue());
                    }
                }
            }

            Map<String, Float> effective = new LinkedHashMap<>();
            Map<String, String> groupWinner = new LinkedHashMap<>();
            for (CatalogItem item : items) {
                if (item.isPreset() || item.isPose()) {
                    continue;
                }
                Float saved = findCaseInsensitive(merged, item.path());
                float val = saved != null ? saved : item.defaultEffectiveValue();
                if (item.isSlider()) {
                    val = clampRange(val, item.min(), item.max());
                } else {
                    val = val > 0.5f ? 1.0f : 0.0f;
                    if (val > 0.5f && !item.group().isEmpty()) {
                        groupWinner.put(item.group(), item.path());
                    }
                }
                effective.put(item.path(), val);
            }

            // Enforce exclusive groups deterministically.
            for (CatalogItem item : items) {
                if (item.isToggle() && !item.group().isEmpty()) {
                    String winner = groupWinner.get(item.group());
                    if (winner != null && !winner.equals(item.path())) {
                        effective.put(item.path(), 0.0f);
                    }
                }
            }
            return Collections.unmodifiableMap(effective);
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
         * Finds an Outfit Set ({@code kind: "preset"}) via exact path, case-insensitive path,
         * leaf name, or bilingual fuzzy token matching.
         */
        public Optional<CatalogItem> findPreset(String query) {
            return matchItem(outfitSets(), query);
        }

        /**
         * Finds any menu item (toggle, slider, preset, or pose) via exact/case-insensitive/fuzzy
         * Italian &amp; English matching.
         */
        public Optional<CatalogItem> findMenuItem(String query) {
            return matchItem(items, query);
        }

        /**
         * Finds a toggle or slider (excluding presets/poses) via exact/fuzzy matching.
         */
        public Optional<CatalogItem> findToggleOrSlider(String query) {
            List<CatalogItem> candidates = items.stream()
                    .filter(i -> i.isToggle() || i.isSlider())
                    .toList();
            return matchItem(candidates, query);
        }

        /**
         * Finds a facial expression toggle via exact/fuzzy Italian &amp; English matching.
         */
        public Optional<CatalogItem> findExpression(String query) {
            return matchItem(expressions(), query);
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
    private static final Map<String, List<String>> BILINGUAL_SYNONYMS;

    static {
        Map<String, GoGoLocoPoseInfo> byId = new LinkedHashMap<>();
        for (GoGoLocoPoseInfo p : GOGOLOCO_POSES) {
            byId.put(p.id(), p);
        }
        POSES_BY_ID = Collections.unmodifiableMap(byId);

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
        Path cfgRoot = gameDir.resolve("config").resolve("fbxskins").toAbsolutePath().normalize();
        Optional<Path> inConfig = findSettingsInRoot(cfgRoot, norm);
        if (inConfig.isPresent()) {
            return inConfig;
        }
        Path libRoot = gameDir.resolve("fbxskins").toAbsolutePath().normalize();
        return findSettingsInRoot(libRoot, norm);
    }

    /**
     * Loads and caches the {@link ModelCatalog} for {@code modelKey} from disk.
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
        Optional<Path> fileOpt = resolveSettingsFile(gameDir, norm);
        if (fileOpt.isEmpty()) {
            return ModelCatalog.empty(norm);
        }
        Path file = fileOpt.get();
        try {
            if (!Files.isRegularFile(file)) {
                return ModelCatalog.empty(norm);
            }
            long size = Files.size(file);
            if (size <= 0 || size > MAX_JSON_BYTES) {
                return ModelCatalog.empty(norm);
            }
            FileTime mtime = Files.getLastModifiedTime(file);
            CachedCatalog cached = CACHE.get(file);
            if (cached != null && cached.size() == size && mtime.equals(cached.mtime())) {
                return cached.catalog();
            }
            String content = Files.readString(file, StandardCharsets.UTF_8);
            ModelCatalog parsed = parseCatalog(norm, content, file);
            CACHE.put(file, new CachedCatalog(file, mtime, size, parsed));
            return parsed;
        } catch (IOException | RuntimeException ignored) {
            return ModelCatalog.empty(norm);
        }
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
        ModelCatalog safeCat = catalog != null ? catalog : ModelCatalog.empty("");
        Map<String, Float> safeOverrides = currentOverrides != null ? currentOverrides : Map.of();
        GoGoLocoState safeGoGo = gogoState != null ? gogoState : GoGoLocoState.DEFAULT;
        Map<String, Float> effective = safeCat.computeEffectiveValues(safeOverrides);
        String activeSet = safeCat.detectActiveOutfitSet(safeOverrides).orElse("");

        JsonObject out = new JsonObject();
        out.addProperty("ok", true);
        out.addProperty("model", safeCat.modelKey());
        out.addProperty("catalogFound", !safeCat.isEmpty());
        out.addProperty("activeOutfitSet", activeSet);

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
        return buildPromptContextBlock(loadCatalog(modelKey), currentOverrides, gogoState);
    }

    public static String buildPromptContextBlock(
            ModelCatalog catalog,
            Map<String, Float> currentOverrides,
            GoGoLocoState gogoState
    ) {
        ModelCatalog safeCat = catalog != null ? catalog : ModelCatalog.empty("");
        Map<String, Float> safeOverrides = currentOverrides != null ? currentOverrides : Map.of();
        GoGoLocoState safeGoGo = gogoState != null ? gogoState : GoGoLocoState.DEFAULT;
        Map<String, Float> effective = safeCat.computeEffectiveValues(safeOverrides);
        String activeSet = safeCat.detectActiveOutfitSet(safeOverrides).orElse("custom/default");

        StringBuilder sb = new StringBuilder();
        sb.append("[LIVE 3D AVATAR & GOGOLOCO STATE]\n");
        sb.append("Active FBX Model: ")
                .append(safeCat.modelKey().isEmpty() ? "(default PNG skin)" : safeCat.modelKey())
                .append('\n');

        if (!safeCat.isEmpty()) {
            sb.append("Current Outfit Set: ").append(activeSet).append('\n');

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

            List<CatalogItem> nonExprToggles = safeCat.toggles().stream()
                    .filter(t -> !t.isExpression())
                    .toList();
            if (!nonExprToggles.isEmpty()) {
                sb.append("Toggles & Material Swaps (use set_outfit / set_outfit_batch):\n");
                Map<String, List<String>> byCat = new LinkedHashMap<>();
                for (CatalogItem t : nonExprToggles) {
                    float v = effective.getOrDefault(t.path(), t.defaultEffectiveValue());
                    String tag = v > 0.5f ? "ON" : "OFF";
                    String entry = t.path() + "=" + tag;
                    byCat.computeIfAbsent(t.category().isEmpty() ? "General" : t.category(), k -> new ArrayList<>())
                            .add(entry);
                }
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
        sb.append("GoGoLoco Poses by Category:\n");
        Map<String, List<String>> posesByCat = new LinkedHashMap<>();
        for (GoGoLocoPoseInfo p : GOGOLOCO_POSES) {
            posesByCat.computeIfAbsent(p.category(), k -> new ArrayList<>()).add(p.id());
        }
        for (Map.Entry<String, List<String>> e : posesByCat.entrySet()) {
            sb.append("  - ").append(e.getKey()).append(": ")
                    .append(String.join(", ", e.getValue())).append('\n');
        }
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

        // Token score fallback against catalog pose ids and labels
        List<String> qTokens = tokenize(trimmed);
        GoGoLocoPoseInfo best = null;
        int bestScore = 0;
        for (GoGoLocoPoseInfo pose : GOGOLOCO_POSES) {
            if ("off".equals(pose.id())) {
                continue;
            }
            int score = scoreTokens(qTokens, tokenize(pose.id() + " " + pose.label()));
            if (score > bestScore) {
                bestScore = score;
                best = pose;
            }
        }
        return bestScore >= 2 && best != null ? Optional.of(best.id()) : Optional.empty();
    }

    // -------------------------------------------------------------------------
    // Bilingual Fuzzy Matcher for Catalog Items
    // -------------------------------------------------------------------------

    private static Optional<CatalogItem> matchItem(List<CatalogItem> candidates, String query) {
        if (candidates == null || candidates.isEmpty() || query == null || query.isBlank()) {
            return Optional.empty();
        }
        String q = query.trim();
        // 1. Exact path match
        for (CatalogItem item : candidates) {
            if (item.path().equals(q)) {
                return Optional.of(item);
            }
        }
        // 2. Case-insensitive path match
        for (CatalogItem item : candidates) {
            if (item.path().equalsIgnoreCase(q)) {
                return Optional.of(item);
            }
        }
        // 3. Exact case-insensitive leaf label match
        for (CatalogItem item : candidates) {
            if (item.label().equalsIgnoreCase(q)) {
                return Optional.of(item);
            }
        }
        // 4. Normalized substring match on leaf or full path
        String normQ = normalizeAlphaNum(q);
        if (normQ.isEmpty()) {
            return Optional.empty();
        }
        CatalogItem substringBest = null;
        int substringBestScore = -1;
        for (CatalogItem item : candidates) {
            String normLeaf = normalizeAlphaNum(item.label());
            String normPath = normalizeAlphaNum(item.path());
            if (normLeaf.equals(normQ) || normPath.equals(normQ)) {
                return Optional.of(item);
            }
            if (normLeaf.contains(normQ) || normQ.contains(normLeaf)) {
                int s = 100 - Math.abs(normLeaf.length() - normQ.length());
                if (s > substringBestScore) {
                    substringBestScore = s;
                    substringBest = item;
                }
            } else if (normPath.contains(normQ)) {
                int s = 60 - Math.abs(normPath.length() - normQ.length());
                if (s > substringBestScore) {
                    substringBestScore = s;
                    substringBest = item;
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
        for (CatalogItem item : candidates) {
            List<String> leafTokens = tokenize(item.label());
            List<String> pathTokens = tokenize(item.path());
            int score = 0;
            for (String qt : expandedQueryTokens) {
                for (String lt : leafTokens) {
                    if (lt.equals(qt)) {
                        score += 5;
                    } else if (lt.length() >= 3 && qt.length() >= 3 && (lt.startsWith(qt) || qt.startsWith(lt))) {
                        score += 3;
                    }
                }
                for (String pt : pathTokens) {
                    if (pt.equals(qt)) {
                        score += 2;
                    }
                }
            }
            if (score > bestScore) {
                bestScore = score;
                best = item;
            }
        }
        return bestScore >= 4 && best != null ? Optional.of(best) : Optional.empty();
    }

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
        try {
            Class<?> fmlPaths = Class.forName("net.neoforged.fml.loading.FMLPaths");
            Object gp = fmlPaths.getField("GAMEDIR").get(null);
            Method getM = gp.getClass().getMethod("get");
            Object res = getM.invoke(gp);
            if (res instanceof Path p) {
                return p;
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
        if (raw == null || raw.isBlank()) {
            return List.of();
        }
        String[] parts = raw.toLowerCase(Locale.ROOT).split("[^\\p{L}\\p{N}]+");
        List<String> out = new ArrayList<>(parts.length);
        for (String p : parts) {
            if (!p.isEmpty()) {
                out.add(p);
            }
        }
        return out;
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
        gameDirOverrideForTest = dir;
        CACHE.clear();
    }

    public static void clearCacheForTest() {
        CACHE.clear();
    }
}
