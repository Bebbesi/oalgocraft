package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Pure-Java formatter converting structured inspector, smoke-test, mod-audit, server-log,
 * and server-perf {@link JsonObject} reports into concise, readable Italian or English
 * in-game chat summaries.
 */
public final class DebugReportFormatter {
    private DebugReportFormatter() {
    }

    public static boolean isItalian(String lang) {
        if (lang == null || lang.isBlank()) {
            return false;
        }
        String norm = lang.trim().toLowerCase(Locale.ROOT);
        return norm.equals("it") || norm.startsWith("it_") || norm.startsWith("it-") || norm.startsWith("ital");
    }

    public static String normalizeLang(String lang) {
        return isItalian(lang) ? "it" : "en";
    }

    /**
     * Auto-dispatches formatting based on {@code reportType} (or fallback structural keys).
     */
    public static String formatReport(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null) {
            return it ? "[Debug] Report vuoto." : "[Debug] Empty report.";
        }
        String type = JsonUtil.getString(json, "reportType", "").toLowerCase(Locale.ROOT);
        return switch (type) {
            case "block_inspect" -> formatBlockInspection(json, lang);
            case "entity_inspect" -> formatEntityInspection(json, lang);
            case "area_inspect" -> formatAreaInspection(json, lang);
            case "smoke_test", "test_block", "test_item", "test_recipe", "test_entity" -> formatSmokeTest(json, lang);
            case "mod_audit" -> formatModAudit(json, lang);
            case "server_perf" -> formatServerPerf(json, lang);
            case "server_logs" -> formatServerLogs(json, lang);
            default -> {
                if (!JsonUtil.getBool(json, "ok", true)) {
                    String err = JsonUtil.getString(json, "error", "unknown error");
                    yield it ? "[Debug] Errore: " + err : "[Debug] Error: " + err;
                }
                if (json.has("tps") && json.has("p95Mspt")) {
                    yield formatServerPerf(json, lang);
                }
                if (json.has("verdict")) {
                    yield formatSmokeTest(json, lang);
                }
                if (json.has("blockId")) {
                    yield formatBlockInspection(json, lang);
                }
                if (json.has("entityType") || json.has("uuid")) {
                    yield formatEntityInspection(json, lang);
                }
                if (json.has("mobHotspots") || json.has("droppedItems")) {
                    yield formatAreaInspection(json, lang);
                }
                if (json.has("modId") && json.has("registered")) {
                    yield formatModAudit(json, lang);
                }
                if (json.has("entries")) {
                    yield formatServerLogs(json, lang);
                }
                yield "[Debug] " + truncate(json.toString(), 220);
            }
        };
    }

    public static String formatBlockInspection(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, it ? "Blocco" : "Block", it);
        }
        String blockId = JsonUtil.getString(json, "blockId", "?");
        String modId = JsonUtil.getString(json, "modId", "?");
        String pos = formatPosObj(json.getAsJsonObject("pos"));
        int blockLight = JsonUtil.getInt(json, "blockLight", -1);
        int skyLight = JsonUtil.getInt(json, "skyLight", -1);
        double hardness = JsonUtil.getDouble(json, "hardness", 0.0);
        int redstone = 0;
        if (json.has("redstone") && json.get("redstone").isJsonObject()) {
            redstone = JsonUtil.getInt(json.getAsJsonObject("redstone"), "bestNeighborSignal", 0);
        }

        StringBuilder sb = new StringBuilder();
        sb.append(it ? "[Blocco] " : "[Block] ")
                .append(blockId)
                .append(" @ ").append(pos)
                .append(" (mod: ").append(modId).append(')');

        if (json.has("properties") && json.get("properties").isJsonObject()) {
            JsonObject props = json.getAsJsonObject("properties");
            if (!props.isEmpty()) {
                sb.append(" | ").append(it ? "Stati: " : "Props: ").append(formatMapPreview(props, 4));
            }
        }

        sb.append(" | ").append(it ? "Luce " : "Light ").append(blockLight).append('/').append(skyLight)
                .append(" | ").append(it ? "Durezza " : "Hardness ").append(formatNum(hardness))
                .append(" | RS=").append(redstone);

        if (json.has("blockEntity") && json.get("blockEntity").isJsonObject()) {
            JsonObject be = json.getAsJsonObject("blockEntity");
            String beType = JsonUtil.getString(be, "typeId", JsonUtil.getString(be, "className", "?"));
            sb.append(" | BE=").append(beType);
        }

        String caps = summarizeCapabilities(json.getAsJsonObject("capabilities"), it);
        if (!caps.isEmpty()) {
            sb.append(" | ").append(caps);
        }

        if (json.has("tags") && json.get("tags").isJsonArray()) {
            JsonArray tags = json.getAsJsonArray("tags");
            if (!tags.isEmpty()) {
                sb.append(" | ").append(it ? "Tag: " : "Tags: ").append(tags.size());
            }
        }
        return sb.toString();
    }

    public static String formatEntityInspection(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, it ? "Entità" : "Entity", it);
        }
        String typeId = JsonUtil.getString(json, "entityType", "?");
        String modId = JsonUtil.getString(json, "modId", "?");
        String uuid = shortenUuid(JsonUtil.getString(json, "uuid", "?"));
        String pos = formatPosObj(json.getAsJsonObject("pos"));

        StringBuilder sb = new StringBuilder();
        sb.append(it ? "[Entità] " : "[Entity] ")
                .append(typeId).append(" (").append(uuid).append(", mod: ").append(modId).append(')')
                .append(" @ ").append(pos);

        if (json.has("health") && json.has("maxHealth")) {
            sb.append(" | HP ").append(formatNum(JsonUtil.getDouble(json, "health", 0.0)))
                    .append('/').append(formatNum(JsonUtil.getDouble(json, "maxHealth", 0.0)));
        }
        if (json.has("activeEffects") && json.get("activeEffects").isJsonArray()) {
            int eff = json.getAsJsonArray("activeEffects").size();
            if (eff > 0) {
                sb.append(" | ").append(it ? "Effetti: " : "Effects: ").append(eff);
            }
        }
        if (json.has("equipment") && json.get("equipment").isJsonObject()) {
            int eq = json.getAsJsonObject("equipment").size();
            if (eq > 0) {
                sb.append(" | ").append(it ? "Equip: " : "Equip: ").append(eq);
            }
        }
        if (json.has("passengers") && json.get("passengers").isJsonArray()) {
            int pax = json.getAsJsonArray("passengers").size();
            if (pax > 0) {
                sb.append(" | ").append(it ? "Passeggeri: " : "Passengers: ").append(pax);
            }
        }
        String vehicle = JsonUtil.getString(json, "vehicleType", "");
        if (!vehicle.isEmpty()) {
            sb.append(" | ").append(it ? "Veicolo: " : "Vehicle: ").append(vehicle);
        }
        return sb.toString();
    }

    public static String formatAreaInspection(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, "Area", it);
        }
        int radius = JsonUtil.getInt(json, "radius", 0);
        int totalEntities = JsonUtil.getInt(json, "totalEntities", 0);
        int droppedItems = JsonUtil.getInt(json, "droppedItems", 0);
        int loadedChunks = JsonUtil.getInt(json, "loadedChunks", 0);
        int tickingBe = JsonUtil.getInt(json, "tickingBlockEntitiesInArea", 0);
        String dim = JsonUtil.getString(json, "dimension", "?");

        StringBuilder sb = new StringBuilder();
        sb.append(it ? "[Area r=" : "[Area r=").append(radius).append(" | ").append(dim).append("] ")
                .append(it ? "Entità: " : "Entities: ").append(totalEntities)
                .append(" | ").append(it ? "Oggetti a terra: " : "Dropped items: ").append(droppedItems)
                .append(" | ").append(it ? "BE attivi: " : "Ticking BE: ").append(tickingBe)
                .append(" | ").append(it ? "Chunk caricati: " : "Loaded chunks: ").append(loadedChunks);

        if (json.has("mobHotspots") && json.get("mobHotspots").isJsonArray()) {
            JsonArray hotspots = json.getAsJsonArray("mobHotspots");
            if (!hotspots.isEmpty()) {
                sb.append(" | ").append(it ? "Hotspot mob: " : "Mob hotspots: ");
                int show = Math.min(3, hotspots.size());
                for (int i = 0; i < show; i++) {
                    if (i > 0) sb.append(", ");
                    JsonObject h = hotspots.get(i).getAsJsonObject();
                    sb.append(JsonUtil.getString(h, "type", "?"))
                            .append(" x").append(JsonUtil.getInt(h, "count", 0));
                }
            }
        }

        if (json.has("hazards") && json.get("hazards").isJsonObject()) {
            JsonObject hz = json.getAsJsonObject("hazards");
            int lava = JsonUtil.getInt(hz, "lava", 0);
            int fire = JsonUtil.getInt(hz, "fire", 0);
            int voidAir = JsonUtil.getInt(hz, "voidAir", 0);
            if (lava > 0 || fire > 0 || voidAir > 0) {
                sb.append(" | ").append(it ? "Rischi: " : "Hazards: ")
                        .append("lava=").append(lava)
                        .append(" fire=").append(fire)
                        .append(" void=").append(voidAir);
            }
        }
        return sb.toString();
    }

    public static String formatSmokeTest(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null) {
            return it ? "[Test] Nessun risultato." : "[Test] No result.";
        }
        String testType = JsonUtil.getString(json, "testType", JsonUtil.getString(json, "reportType", "test"));
        String target = JsonUtil.getString(json, "target", "?");
        boolean passed = "PASS".equalsIgnoreCase(JsonUtil.getString(json, "verdict", ""))
                || (JsonUtil.getBool(json, "ok", false) && !json.has("verdict"));
        String verdict = passed ? "PASS" : "FAIL";
        long elapsedMs = JsonUtil.getLong(json, "elapsedMs", -1L);
        int logErrs = JsonUtil.getInt(json, "capturedErrorCount", 0);
        int logWarns = JsonUtil.getInt(json, "capturedWarnCount", 0);

        StringBuilder sb = new StringBuilder();
        sb.append("[Test ").append(verdict).append("] ").append(testType).append(' ').append(target);
        if (elapsedMs >= 0L) {
            sb.append(" (").append(elapsedMs).append(" ms)");
        }
        if (json.has("summary") && !JsonUtil.getString(json, "summary", "").isEmpty()) {
            sb.append(" — ").append(JsonUtil.getString(json, "summary", ""));
        } else if (!passed && json.has("error")) {
            sb.append(" — ").append(JsonUtil.getString(json, "error", "unknown"));
        }
        if (logErrs > 0 || logWarns > 0) {
            sb.append(" | ").append(it ? "Log: " : "Logs: ")
                    .append(logErrs).append(" ERR, ").append(logWarns).append(" WARN");
        }
        if (json.has("cleanedUp")) {
            boolean cleaned = JsonUtil.getBool(json, "cleanedUp", false);
            if (cleaned) {
                sb.append(it ? " | Ripristinato" : " | Cleaned up");
            }
        }
        return sb.toString();
    }

    public static String formatModAudit(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, it ? "Audit Mod" : "Mod Audit", it);
        }
        String modId = JsonUtil.getString(json, "modId", "?");
        JsonObject reg = json.has("registered") && json.get("registered").isJsonObject()
                ? json.getAsJsonObject("registered")
                : new JsonObject();
        int blocks = JsonUtil.getInt(reg, "blocks", 0);
        int items = JsonUtil.getInt(reg, "items", 0);
        int entities = JsonUtil.getInt(reg, "entities", 0);
        int recipes = JsonUtil.getInt(reg, "recipes", 0);
        int issues = json.has("issues") && json.get("issues").isJsonArray()
                ? json.getAsJsonArray("issues").size()
                : 0;

        StringBuilder sb = new StringBuilder();
        sb.append(it ? "[Audit Mod] " : "[Mod Audit] ").append(modId)
                .append(": ").append(blocks).append(it ? " blocchi, " : " blocks, ")
                .append(items).append(" items, ")
                .append(entities).append(it ? " entità, " : " entities, ")
                .append(recipes).append(it ? " ricette" : " recipes");
        if (issues > 0) {
            sb.append(" | ").append(it ? "Anomalie: " : "Issues: ").append(issues);
        } else {
            sb.append(it ? " | Nessuna anomalia rilevata" : " | No issues flagged");
        }
        return sb.toString();
    }

    public static String formatServerPerf(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, "Perf", it);
        }
        double tps = JsonUtil.getDouble(json, "tps", 20.0);
        double mean = JsonUtil.getDouble(json, "meanMspt", 0.0);
        double p95 = JsonUtil.getDouble(json, "p95Mspt", 0.0);
        double max = JsonUtil.getDouble(json, "maxMspt", 0.0);
        String health = JsonUtil.getString(json, "health", "HEALTHY");
        String healthLocalized = localizeHealth(health, it);
        int chunks = JsonUtil.getInt(json, "totalLoadedChunks", 0);
        int entities = JsonUtil.getInt(json, "totalEntities", 0);
        int bes = JsonUtil.getInt(json, "totalBlockEntities", 0);

        StringBuilder sb = new StringBuilder();
        sb.append("[Perf ").append(healthLocalized).append("] ")
                .append("TPS ").append(formatNum(tps))
                .append(" | MSPT ").append(formatNum(mean))
                .append(" (p95 ").append(formatNum(p95))
                .append(", max ").append(formatNum(max)).append(')');

        if (json.has("jvm") && json.get("jvm").isJsonObject()) {
            JsonObject jvm = json.getAsJsonObject("jvm");
            double used = JsonUtil.getDouble(jvm, "heapUsedMb", 0.0);
            double maxHeap = JsonUtil.getDouble(jvm, "heapMaxMb", 0.0);
            int threads = JsonUtil.getInt(jvm, "threadCount", 0);
            sb.append(" | Heap ").append(Math.round(used)).append('/').append(Math.round(maxHeap)).append(" MB")
                    .append(" | ").append(it ? "Thread " : "Threads ").append(threads);
        }

        sb.append(" | ").append(it ? "Chunk " : "Chunks ").append(chunks)
                .append(", ").append(it ? "Entità " : "Entities ").append(entities)
                .append(", BE ").append(bes);
        return sb.toString();
    }

    public static String formatServerLogs(JsonObject json, String lang) {
        boolean it = isItalian(lang);
        if (json == null || !JsonUtil.getBool(json, "ok", true)) {
            return formatError(json, "Logs", it);
        }
        int warn = JsonUtil.getInt(json, "warnCount", 0);
        int err = JsonUtil.getInt(json, "errorCount", 0);
        int fatal = JsonUtil.getInt(json, "fatalCount", 0);
        int count = JsonUtil.getInt(json, "count", 0);

        StringBuilder sb = new StringBuilder();
        sb.append(it ? "[Log Server] " : "[Server Logs] ")
                .append(count).append(it ? " voci" : " entries")
                .append(" (").append(fatal).append(" FATAL, ")
                .append(err).append(" ERROR, ")
                .append(warn).append(" WARN)");

        if (json.has("entries") && json.get("entries").isJsonArray()) {
            JsonArray arr = json.getAsJsonArray("entries");
            if (!arr.isEmpty() && arr.get(arr.size() - 1).isJsonObject()) {
                JsonObject last = arr.get(arr.size() - 1).getAsJsonObject();
                sb.append(" | ").append(it ? "Ultimo: " : "Latest: ")
                        .append('[').append(JsonUtil.getString(last, "level", "?")).append("] ")
                        .append(truncate(JsonUtil.getString(last, "message", ""), 90));
            }
        }
        return sb.toString();
    }

    private static String localizeHealth(String health, boolean it) {
        if (!it) {
            return health;
        }
        return switch (health.toUpperCase(Locale.ROOT)) {
            case "HEALTHY" -> "OTTIMO";
            case "BUSY" -> "CARICO";
            case "LAGGING" -> "LAG";
            case "CRITICAL" -> "CRITICO";
            default -> health;
        };
    }

    private static String summarizeCapabilities(JsonObject caps, boolean it) {
        if (caps == null || caps.isEmpty()) {
            return "";
        }
        List<String> parts = new ArrayList<>(3);
        if (caps.has("item") && caps.get("item").isJsonObject()) {
            int slots = JsonUtil.getInt(caps.getAsJsonObject("item"), "slots", 0);
            parts.add("Item(" + slots + "s)");
        }
        if (caps.has("fluid") && caps.get("fluid").isJsonObject()) {
            JsonObject f = caps.getAsJsonObject("fluid");
            long mb = JsonUtil.getLong(f, "totalMb", 0L);
            long cap = JsonUtil.getLong(f, "totalCapacityMb", 0L);
            parts.add("Fluid(" + mb + "/" + cap + "mB)");
        }
        if (caps.has("energy") && caps.get("energy").isJsonObject()) {
            JsonObject e = caps.getAsJsonObject("energy");
            long stored = JsonUtil.getLong(e, "stored", 0L);
            long cap = JsonUtil.getLong(e, "capacity", 0L);
            parts.add("FE(" + stored + "/" + cap + ")");
        }
        if (parts.isEmpty()) {
            return "";
        }
        return (it ? "Cap: " : "Caps: ") + String.join(", ", parts);
    }

    private static String formatError(JsonObject json, String prefix, boolean it) {
        String err = json != null ? JsonUtil.getString(json, "error", "unknown error") : "null response";
        return "[" + prefix + "] " + (it ? "Errore: " : "Error: ") + err;
    }

    private static String formatPosObj(JsonObject pos) {
        if (pos == null) {
            return "(?, ?, ?)";
        }
        if (pos.has("x") && pos.has("y") && pos.has("z")) {
            return "(" + formatNum(JsonUtil.getDouble(pos, "x", 0.0))
                    + ", " + formatNum(JsonUtil.getDouble(pos, "y", 0.0))
                    + ", " + formatNum(JsonUtil.getDouble(pos, "z", 0.0)) + ")";
        }
        return "(?, ?, ?)";
    }

    private static String formatMapPreview(JsonObject obj, int maxEntries) {
        StringBuilder sb = new StringBuilder();
        int i = 0;
        for (Map.Entry<String, JsonElement> en : obj.entrySet()) {
            if (i >= maxEntries) {
                sb.append(", ...");
                break;
            }
            if (i > 0) sb.append(", ");
            JsonElement val = en.getValue();
            sb.append(en.getKey()).append('=').append(val.isJsonPrimitive() ? val.getAsString() : val.toString());
            i++;
        }
        return sb.toString();
    }

    private static String shortenUuid(String uuid) {
        if (uuid == null || uuid.length() <= 8) {
            return uuid != null ? uuid : "?";
        }
        return uuid.substring(0, 8);
    }

    private static String formatNum(double value) {
        if (!Double.isFinite(value)) {
            return "0";
        }
        if (Math.abs(value - Math.rint(value)) < 1e-6) {
            return Long.toString(Math.round(value));
        }
        return String.format(Locale.ROOT, "%.2f", value);
    }

    private static String truncate(String s, int maxLen) {
        if (s == null) {
            return "";
        }
        String single = s.replace('\r', ' ').replace('\n', ' ');
        if (single.length() <= maxLen) {
            return single;
        }
        return single.substring(0, Math.max(0, maxLen - 3)) + "...";
    }
}
