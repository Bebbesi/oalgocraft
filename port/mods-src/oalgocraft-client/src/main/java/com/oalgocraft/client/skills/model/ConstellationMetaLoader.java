package com.oalgocraft.client.skills.model;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceManager;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Loads and caches {@code config/puffish_skills/categories/classes/constellation_meta.json}
 * ({@code schema_version: 1}) with resource fallback and graceful degradation to
 * {@link ConstellationMeta#EMPTY} when missing or malformed.
 */
public final class ConstellationMetaLoader {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-skills");

    public static final int SUPPORTED_SCHEMA_VERSION = 1;
    public static final String DEFAULT_CATEGORY_ID = "puffish_skills:classes";
    public static final String RELATIVE_CONFIG_PATH = "puffish_skills/categories/classes/constellation_meta.json";
    public static final String RESOURCE_NAMESPACE = "oalgocraft";
    public static final String RESOURCE_PATH = "constellation_meta.json";

    private static final Object CACHE_LOCK = new Object();
    private static volatile CacheEntry cachedEntry = null;
    private static volatile String lastWarnKey = null;

    private record CacheEntry(Path sourcePath, long lastModifiedMs, long fileSize, ConstellationMeta meta) {}

    private ConstellationMetaLoader() {}

    /**
     * Loads the constellation metadata using cached disk lookup with mtime/size validation,
     * falling back to Minecraft ResourceManager / classpath resources and finally
     * {@link ConstellationMeta#EMPTY}. Never throws.
     */
    public static ConstellationMeta load() {
        Optional<Path> configPathOpt = resolveConfigPath();
        synchronized (CACHE_LOCK) {
            if (configPathOpt.isPresent()) {
                Path path = configPathOpt.get();
                if (Files.isRegularFile(path)) {
                    long mtime = safeLastModified(path);
                    long size = safeFileSize(path);
                    CacheEntry existing = cachedEntry;
                    if (existing != null
                            && path.equals(existing.sourcePath())
                            && existing.lastModifiedMs() == mtime
                            && existing.fileSize() == size) {
                        return existing.meta();
                    }
                    ConstellationMeta parsed = loadFromPath(path);
                    if (!parsed.isEmpty()) {
                        cachedEntry = new CacheEntry(path, mtime, size, parsed);
                        lastWarnKey = null;
                        return parsed;
                    }
                    // Disk file existed but was malformed; fall through to resource fallback.
                }
            }

            CacheEntry existing = cachedEntry;
            if (existing != null && existing.sourcePath() == null && !existing.meta().isEmpty()) {
                return existing.meta();
            }

            ConstellationMeta resourceMeta = loadFromResourceFallback();
            if (!resourceMeta.isEmpty()) {
                cachedEntry = new CacheEntry(null, -1L, -1L, resourceMeta);
                lastWarnKey = null;
                return resourceMeta;
            }

            warnOnce("missing_all", "[oalgocraft-skills] constellation_meta.json unavailable from config or resources; falling back to empty meta.");
            return ConstellationMeta.EMPTY;
        }
    }

    /**
     * Clears the in-memory cache and immediately reloads metadata.
     */
    public static ConstellationMeta reload() {
        clearCache();
        return load();
    }

    /**
     * Clears any cached {@link ConstellationMeta} instance (safe to call on world logout or tests).
     */
    public static void clearCache() {
        synchronized (CACHE_LOCK) {
            cachedEntry = null;
            lastWarnKey = null;
        }
    }

    /**
     * Loads and parses a specific {@code constellation_meta.json} file directly without
     * mutating the global cache. Returns {@link ConstellationMeta#EMPTY} on any missing,
     * unreadable, or malformed file. Never throws.
     */
    public static ConstellationMeta loadFromPath(Path path) {
        if (path == null || !Files.isRegularFile(path)) {
            return ConstellationMeta.EMPTY;
        }
        try (Reader reader = Files.newBufferedReader(path, StandardCharsets.UTF_8)) {
            return parse(reader, path.toString());
        } catch (IOException e) {
            warnOnce("io:" + path, "[oalgocraft-skills] Failed reading constellation metadata from {}: {}", path, e.getMessage());
            return ConstellationMeta.EMPTY;
        } catch (RuntimeException e) {
            warnOnce("rt:" + path, "[oalgocraft-skills] Unexpected error loading constellation metadata from {}: {}", path, e.getMessage());
            return ConstellationMeta.EMPTY;
        }
    }

    /**
     * Pure JSON string parser suitable for headless unit tests.
     * Returns {@link ConstellationMeta#EMPTY} if null, blank, malformed, or unsupported schema version.
     */
    public static ConstellationMeta parse(String json) {
        if (json == null || json.isBlank()) {
            return ConstellationMeta.EMPTY;
        }
        try {
            JsonElement root = JsonParser.parseString(json);
            return parseRoot(root, "<string>");
        } catch (RuntimeException e) {
            LOGGER.warn("[oalgocraft-skills] Malformed constellation_meta.json string: {}", e.getMessage());
            return ConstellationMeta.EMPTY;
        }
    }

    /**
     * Pure streaming JSON parser. Returns {@link ConstellationMeta#EMPTY} on any parse/schema error.
     */
    public static ConstellationMeta parse(Reader reader) {
        return parse(reader, "<reader>");
    }

    private static ConstellationMeta parse(Reader reader, String sourceLabel) {
        if (reader == null) {
            return ConstellationMeta.EMPTY;
        }
        try {
            JsonElement root = JsonParser.parseReader(reader);
            return parseRoot(root, sourceLabel);
        } catch (RuntimeException e) {
            warnOnce("parse:" + sourceLabel, "[oalgocraft-skills] Malformed constellation metadata ({}): {}", sourceLabel, e.getMessage());
            return ConstellationMeta.EMPTY;
        }
    }

    /**
     * Resolves the runtime config path from NeoForge {@code FMLPaths.CONFIGDIR} or
     * {@code Minecraft.getInstance().gameDirectory}. Safe to call in headless tests.
     */
    public static Optional<Path> resolveConfigPath() {
        try {
            Path configDir = FMLPaths.CONFIGDIR.get();
            if (configDir != null) {
                Path candidate = configDir.resolve(RELATIVE_CONFIG_PATH);
                if (Files.isRegularFile(candidate)) {
                    return Optional.of(candidate);
                }
            }
        } catch (Throwable ignored) {
            // Headless unit test or early bootstrap without FMLPaths.
        }

        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.gameDirectory != null) {
                Path candidate = mc.gameDirectory.toPath().resolve("config").resolve(RELATIVE_CONFIG_PATH);
                if (Files.isRegularFile(candidate)) {
                    return Optional.of(candidate);
                }
            }
        } catch (Throwable ignored) {
            // Headless unit test without Minecraft instance.
        }

        return Optional.empty();
    }

    /**
     * Parses a hex RGB string such as {@code "#E08E45"} or {@code "E08E45"} into a 24-bit RGB integer.
     */
    public static int parseHexRgb(String hex, int fallbackRgb) {
        if (hex == null || hex.isBlank()) {
            return fallbackRgb & 0x00FFFFFF;
        }
        String s = hex.trim();
        if (s.startsWith("#")) {
            s = s.substring(1);
        } else if (s.startsWith("0x") || s.startsWith("0X")) {
            s = s.substring(2);
        }
        if (s.length() == 8) {
            s = s.substring(2);
        }
        if (s.length() != 6) {
            return fallbackRgb & 0x00FFFFFF;
        }
        try {
            return Integer.parseInt(s, 16) & 0x00FFFFFF;
        } catch (NumberFormatException e) {
            return fallbackRgb & 0x00FFFFFF;
        }
    }

    private static ConstellationMeta loadFromResourceFallback() {
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null) {
                ResourceManager rm = mc.getResourceManager();
                if (rm != null) {
                    Identifier id = Identifier.fromNamespaceAndPath(RESOURCE_NAMESPACE, RESOURCE_PATH);
                    Optional<Resource> res = rm.getResource(id);
                    if (res.isPresent()) {
                        try (Reader reader = res.get().openAsReader()) {
                            ConstellationMeta meta = parse(reader, id.toString());
                            if (!meta.isEmpty()) {
                                return meta;
                            }
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
            // Headless test or resource manager unavailable.
        }

        try (InputStream in = ConstellationMetaLoader.class.getResourceAsStream(
                "/assets/" + RESOURCE_NAMESPACE + "/" + RESOURCE_PATH)) {
            if (in != null) {
                try (Reader reader = new InputStreamReader(in, StandardCharsets.UTF_8)) {
                    return parse(reader, "classpath:/assets/" + RESOURCE_NAMESPACE + "/" + RESOURCE_PATH);
                }
            }
        } catch (IOException | RuntimeException ignored) {
            // No embedded resource fallback present.
        }

        return ConstellationMeta.EMPTY;
    }

    private static ConstellationMeta parseRoot(JsonElement rootEl, String sourceLabel) {
        if (rootEl == null || !rootEl.isJsonObject()) {
            warnOnce("nonobj:" + sourceLabel, "[oalgocraft-skills] constellation_meta ({}) root is not a JSON object", sourceLabel);
            return ConstellationMeta.EMPTY;
        }
        JsonObject root = rootEl.getAsJsonObject();

        int schemaVersion = getInt(root, "schema_version", -1);
        if (schemaVersion != SUPPORTED_SCHEMA_VERSION) {
            warnOnce("schema:" + sourceLabel + ":" + schemaVersion,
                    "[oalgocraft-skills] Unsupported constellation_meta schema_version={} in {} (expected {})",
                    schemaVersion, sourceLabel, SUPPORTED_SCHEMA_VERSION);
            return ConstellationMeta.EMPTY;
        }

        String categoryId = getString(root, "category_id", DEFAULT_CATEGORY_ID);
        Map<SkillTier, TierMeta> tiers = parseTiers(getObject(root, "tiers"));
        List<BranchMeta> branches = parseBranches(getArray(root, "branches"));
        List<BridgeMeta> bridges = parseBridges(getArray(root, "bridges"));
        Map<String, NodeMeta> nodes = parseNodes(getObject(root, "nodes"), tiers);
        if (nodes.isEmpty()) {
            warnOnce("empty_nodes:" + sourceLabel, "[oalgocraft-skills] constellation_meta ({}) contains zero valid nodes", sourceLabel);
            return ConstellationMeta.EMPTY;
        }
        List<EdgeMeta> edges = parseEdges(getArray(root, "edges"));
        CanvasConfig canvas = parseCanvas(getObject(root, "canvas"), nodes);

        return ConstellationMeta.of(
                schemaVersion,
                categoryId,
                canvas,
                tiers,
                branches,
                bridges,
                nodes,
                edges);
    }

    private static CanvasConfig parseCanvas(JsonObject obj, Map<String, NodeMeta> nodes) {
        if (obj == null) {
            CanvasBounds computed = computeBoundsFromNodes(nodes);
            return new CanvasConfig(
                    0, 0, computed,
                    CanvasConfig.DEFAULT.astrolabeRings(),
                    CanvasConfig.DEFAULT.bridgeRingRadius(),
                    CanvasConfig.DEFAULT.meridianX(),
                    CanvasConfig.DEFAULT.defaultZoom(),
                    CanvasConfig.DEFAULT.minZoom(),
                    CanvasConfig.DEFAULT.maxZoom(),
                    CanvasPalette.DEFAULT);
        }

        int centerX = 0;
        int centerY = 0;
        JsonArray centerArr = getArray(obj, "center");
        if (centerArr != null && centerArr.size() >= 2) {
            centerX = asInt(centerArr.get(0), 0);
            centerY = asInt(centerArr.get(1), 0);
        }

        CanvasBounds bounds;
        JsonObject boundsObj = getObject(obj, "bounds");
        if (boundsObj != null
                && boundsObj.has("min_x") && boundsObj.has("max_x")
                && boundsObj.has("min_y") && boundsObj.has("max_y")) {
            bounds = new CanvasBounds(
                    getInt(boundsObj, "min_x", 0),
                    getInt(boundsObj, "max_x", 0),
                    getInt(boundsObj, "min_y", 0),
                    getInt(boundsObj, "max_y", 0));
        } else {
            bounds = computeBoundsFromNodes(nodes);
        }

        List<Integer> rings = new ArrayList<>();
        JsonArray ringsArr = getArray(obj, "astrolabe_rings");
        if (ringsArr != null) {
            for (JsonElement el : ringsArr) {
                int r = asInt(el, -1);
                if (r > 0) {
                    rings.add(r);
                }
            }
        }
        if (rings.isEmpty()) {
            rings = CanvasConfig.DEFAULT.astrolabeRings();
        }

        int bridgeRingRadius = getInt(obj, "bridge_ring_radius", CanvasConfig.DEFAULT.bridgeRingRadius());
        int meridianX = getInt(obj, "meridian_x", 0);
        float defaultZoom = getFloat(obj, "default_zoom", CanvasConfig.DEFAULT.defaultZoom());
        float minZoom = getFloat(obj, "min_zoom", CanvasConfig.DEFAULT.minZoom());
        float maxZoom = getFloat(obj, "max_zoom", CanvasConfig.DEFAULT.maxZoom());
        CanvasPalette palette = parsePalette(getObject(obj, "bg_palette"));

        return new CanvasConfig(
                centerX, centerY, bounds, rings, bridgeRingRadius, meridianX,
                defaultZoom, minZoom, maxZoom, palette);
    }

    private static CanvasPalette parsePalette(JsonObject obj) {
        if (obj == null) {
            return CanvasPalette.DEFAULT;
        }
        String skyCenter = getString(obj, "sky_center", CanvasPalette.DEFAULT.skyCenterHex());
        String skyEdge = getString(obj, "sky_edge", CanvasPalette.DEFAULT.skyEdgeHex());
        String ringStroke = getString(obj, "ring_stroke", CanvasPalette.DEFAULT.ringStrokeHex());
        String meridianStroke = getString(obj, "meridian_stroke", CanvasPalette.DEFAULT.meridianStrokeHex());
        String nexusGold = getString(obj, "nexus_gold", CanvasPalette.DEFAULT.nexusGoldHex());
        String bridgeStarlight = getString(obj, "bridge_starlight", CanvasPalette.DEFAULT.bridgeStarlightHex());

        return new CanvasPalette(
                skyCenter, parseHexRgb(skyCenter, CanvasPalette.DEFAULT.skyCenterRgb()),
                skyEdge, parseHexRgb(skyEdge, CanvasPalette.DEFAULT.skyEdgeRgb()),
                ringStroke, parseHexRgb(ringStroke, CanvasPalette.DEFAULT.ringStrokeRgb()),
                meridianStroke, parseHexRgb(meridianStroke, CanvasPalette.DEFAULT.meridianStrokeRgb()),
                nexusGold, parseHexRgb(nexusGold, CanvasPalette.DEFAULT.nexusGoldRgb()),
                bridgeStarlight, parseHexRgb(bridgeStarlight, CanvasPalette.DEFAULT.bridgeStarlightRgb()));
    }

    private static Map<SkillTier, TierMeta> parseTiers(JsonObject obj) {
        EnumMap<SkillTier, TierMeta> tiers = new EnumMap<>(SkillTier.class);
        for (SkillTier tier : SkillTier.values()) {
            tiers.put(tier, tier.defaultMeta());
        }
        if (obj == null) {
            return tiers;
        }
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            if (!entry.getValue().isJsonObject()) {
                continue;
            }
            SkillTier tier = SkillTier.fromId(entry.getKey());
            JsonObject t = entry.getValue().getAsJsonObject();
            tiers.put(tier, new TierMeta(
                    tier,
                    getFloat(t, "size", tier.defaultSize()),
                    getInt(t, "frame_px", tier.defaultFramePx()),
                    getInt(t, "icon_px", tier.defaultIconPx()),
                    getInt(t, "cost", tier.defaultCost()),
                    getInt(t, "required_spent_points", tier.defaultRequiredSpentPoints()),
                    getString(t, "frame_tint", tier.neutralFrameTexturePath()),
                    getInt(t, "glow_radius", tier.defaultGlowRadius()),
                    getFloat(t, "pulse_speed", tier.defaultPulseSpeed())));
        }
        return tiers;
    }

    private static List<BranchMeta> parseBranches(JsonArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<BranchMeta> branches = new ArrayList<>(arr.size());
        for (JsonElement el : arr) {
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject b = el.getAsJsonObject();
            String id = getString(b, "id", "");
            if (id.isBlank()) {
                continue;
            }
            String accentHex = getString(b, "accent_hex", "#FFFFFF");
            String nebulaHex = getString(b, "nebula_hex", "#223355");

            List<String> keystones = new ArrayList<>();
            JsonArray ksArr = getArray(b, "keystone_node_ids");
            if (ksArr != null) {
                for (JsonElement ks : ksArr) {
                    String ksId = asString(ks, "");
                    if (!ksId.isBlank()) {
                        keystones.add(ksId);
                    }
                }
            }

            int anchorX = 0;
            int anchorY = 0;
            JsonArray anchorArr = getArray(b, "label_anchor");
            if (anchorArr != null && anchorArr.size() >= 2) {
                anchorX = asInt(anchorArr.get(0), 0);
                anchorY = asInt(anchorArr.get(1), 0);
            }

            branches.add(new BranchMeta(
                    id,
                    getString(b, "group", ""),
                    getString(b, "constellation_name", ""),
                    getDouble(b, "angle_deg", 0.0),
                    getDouble(b, "wedge_half_deg", 18.0),
                    accentHex,
                    parseHexRgb(accentHex, 0xFFFFFF),
                    nebulaHex,
                    parseHexRgb(nebulaHex, 0x223355),
                    getString(b, "emblem_icon", ""),
                    getString(b, "title_key", "oalgocraft.skill.branch." + id + ".title"),
                    getString(b, "short_key", "oalgocraft.skill.branch." + id + ".short"),
                    getString(b, "tagline_key", "oalgocraft.skill.branch." + id + ".tagline"),
                    getString(b, "entry_node_id", ""),
                    keystones,
                    anchorX,
                    anchorY));
        }
        return branches;
    }

    private static List<BridgeMeta> parseBridges(JsonArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<BridgeMeta> bridges = new ArrayList<>(arr.size());
        for (JsonElement el : arr) {
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject b = el.getAsJsonObject();
            String id = getString(b, "id", "");
            if (id.isBlank()) {
                continue;
            }
            String colorA = getString(b, "color_a", "#E8F0FF");
            String colorB = getString(b, "color_b", "#E8F0FF");
            String accent = getString(b, "accent_hex", "#E8F0FF");
            bridges.add(new BridgeMeta(
                    id,
                    getString(b, "slot", ""),
                    getString(b, "branch_a", ""),
                    getString(b, "branch_b", ""),
                    getDouble(b, "angle_deg", 0.0),
                    getInt(b, "x", 0),
                    getInt(b, "y", 0),
                    getString(b, "anchor_a_node_id", ""),
                    getString(b, "anchor_b_node_id", ""),
                    colorA,
                    parseHexRgb(colorA, 0xE8F0FF),
                    colorB,
                    parseHexRgb(colorB, 0xE8F0FF),
                    accent,
                    parseHexRgb(accent, 0xE8F0FF),
                    getString(b, "icon", "")));
        }
        return bridges;
    }

    private static Map<String, NodeMeta> parseNodes(JsonObject obj, Map<SkillTier, TierMeta> tiers) {
        if (obj == null || obj.isEmpty()) {
            return Map.of();
        }
        Map<String, NodeMeta> nodes = new LinkedHashMap<>(obj.size());
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            String nodeId = entry.getKey();
            if (nodeId == null || nodeId.isBlank() || !entry.getValue().isJsonObject()) {
                continue;
            }
            JsonObject n = entry.getValue().getAsJsonObject();
            SkillTier tier = SkillTier.fromId(getString(n, "tier", "minor"));
            TierMeta tierMeta = tiers.getOrDefault(tier, tier.defaultMeta());
            String accentHex = getString(n, "accent_hex", "#FFFFFF");
            nodes.put(nodeId, new NodeMeta(
                    nodeId,
                    getString(n, "branch", ""),
                    getString(n, "slot", ""),
                    tier,
                    getInt(n, "x", 0),
                    getInt(n, "y", 0),
                    getFloat(n, "size", tierMeta.size()),
                    accentHex,
                    parseHexRgb(accentHex, 0xFFFFFF),
                    getString(n, "icon", ""),
                    getInt(n, "depth", 0),
                    getInt(n, "cost", tierMeta.cost()),
                    getInt(n, "required_spent_points", tierMeta.requiredSpentPoints())));
        }
        return nodes;
    }

    private static List<EdgeMeta> parseEdges(JsonArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<EdgeMeta> edges = new ArrayList<>(arr.size());
        for (JsonElement el : arr) {
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject e = el.getAsJsonObject();
            String from = getString(e, "from", "");
            String to = getString(e, "to", "");
            if (from.isBlank() || to.isBlank()) {
                continue;
            }
            String colorFrom = getString(e, "color_from", "#FFFFFF");
            String colorTo = getString(e, "color_to", colorFrom);
            edges.add(new EdgeMeta(
                    from,
                    to,
                    getString(e, "style", EdgeMeta.STYLE_CONSTELLATION),
                    getString(e, "branch", ""),
                    colorFrom,
                    parseHexRgb(colorFrom, 0xFFFFFF),
                    colorTo,
                    parseHexRgb(colorTo, 0xFFFFFF)));
        }
        return edges;
    }

    private static CanvasBounds computeBoundsFromNodes(Map<String, NodeMeta> nodes) {
        if (nodes == null || nodes.isEmpty()) {
            return CanvasBounds.EMPTY;
        }
        int minX = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int minY = Integer.MAX_VALUE;
        int maxY = Integer.MIN_VALUE;
        for (NodeMeta node : nodes.values()) {
            minX = Math.min(minX, node.x());
            maxX = Math.max(maxX, node.x());
            minY = Math.min(minY, node.y());
            maxY = Math.max(maxY, node.y());
        }
        return new CanvasBounds(minX, maxX, minY, maxY);
    }

    private static JsonObject getObject(JsonObject parent, String key) {
        if (parent == null || !parent.has(key)) {
            return null;
        }
        JsonElement el = parent.get(key);
        return el != null && el.isJsonObject() ? el.getAsJsonObject() : null;
    }

    private static JsonArray getArray(JsonObject parent, String key) {
        if (parent == null || !parent.has(key)) {
            return null;
        }
        JsonElement el = parent.get(key);
        return el != null && el.isJsonArray() ? el.getAsJsonArray() : null;
    }

    private static String getString(JsonObject obj, String key, String fallback) {
        if (obj == null || !obj.has(key)) {
            return fallback;
        }
        return asString(obj.get(key), fallback);
    }

    private static String asString(JsonElement el, String fallback) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return fallback;
        }
        try {
            return el.getAsString();
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static int getInt(JsonObject obj, String key, int fallback) {
        if (obj == null || !obj.has(key)) {
            return fallback;
        }
        return asInt(obj.get(key), fallback);
    }

    private static int asInt(JsonElement el, int fallback) {
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return fallback;
        }
        try {
            return el.getAsInt();
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static float getFloat(JsonObject obj, String key, float fallback) {
        if (obj == null || !obj.has(key)) {
            return fallback;
        }
        JsonElement el = obj.get(key);
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return fallback;
        }
        try {
            float v = el.getAsFloat();
            return Float.isFinite(v) ? v : fallback;
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static double getDouble(JsonObject obj, String key, double fallback) {
        if (obj == null || !obj.has(key)) {
            return fallback;
        }
        JsonElement el = obj.get(key);
        if (el == null || el.isJsonNull() || !el.isJsonPrimitive()) {
            return fallback;
        }
        try {
            double v = el.getAsDouble();
            return Double.isFinite(v) ? v : fallback;
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static long safeLastModified(Path path) {
        try {
            return Files.getLastModifiedTime(path).toMillis();
        } catch (IOException e) {
            return -1L;
        }
    }

    private static long safeFileSize(Path path) {
        try {
            return Files.size(path);
        } catch (IOException e) {
            return -1L;
        }
    }

    private static void warnOnce(String key, String message, Object... args) {
        if (!key.equals(lastWarnKey)) {
            lastWarnKey = key;
            LOGGER.warn(message, args);
        }
    }
}
