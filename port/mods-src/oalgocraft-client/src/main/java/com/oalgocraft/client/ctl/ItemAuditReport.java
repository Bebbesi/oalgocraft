package com.oalgocraft.client.ctl;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.regex.Pattern;

/**
 * Pure-Java collector, classifier, JSON serializer, and file writer for {@link ItemAuditor}.
 *
 * <p>Intentionally free of Minecraft/LWJGL references so it can be unit-tested headlessly
 * under JUnit 5 without loading Minecraft classes.
 */
public final class ItemAuditReport {
    public static final int DEFAULT_TOP_LIMIT = 50;
    public static final int MAX_TOP_LIMIT = 500;
    private static final int TOP_NAMESPACES_LIMIT = 30;
    private static final int MAX_ERROR_LEN = 240;

    private static final Pattern RAW_KEY_PATTERN = Pattern.compile(
            "^(?:item|block|entity|fluid|effect|enchantment|biome|container|gui|tooltip|tag|attribute)"
                    + "\\.[a-z0-9_\\-]+\\.[a-z0-9_.\\-/]+$"
    );

    private static final Gson PRETTY_GSON = new GsonBuilder().setPrettyPrinting().create();

    private ItemAuditReport() {}

    /**
     * Returns {@code true} if {@code text} looks like an untranslated Minecraft localization key
     * such as {@code item.mymod.foo} or {@code block.mymod.bar_baz}.
     */
    public static boolean looksRawTranslationKey(String text) {
        if (text == null) {
            return false;
        }
        String trimmed = text.trim();
        if (trimmed.isEmpty() || trimmed.indexOf(' ') >= 0) {
            return false;
        }
        return RAW_KEY_PATTERN.matcher(trimmed).matches();
    }

    /**
     * Formats a {@link Throwable} concisely as {@code ClassName: message @ topFrame}.
     */
    public static String formatThrowable(Throwable t) {
        if (t == null) {
            return "null";
        }
        StringBuilder sb = new StringBuilder();
        sb.append(t.getClass().getSimpleName());
        String msg = t.getMessage();
        if (msg != null && !msg.isBlank()) {
            sb.append(": ").append(msg.replace('\n', ' ').replace('\r', ' ').trim());
        }
        StackTraceElement[] trace = t.getStackTrace();
        if (trace != null && trace.length > 0) {
            StackTraceElement top = trace[0];
            sb.append(" @ ").append(top.getClassName()).append('.').append(top.getMethodName())
                    .append(':').append(top.getLineNumber());
        }
        String out = sb.toString();
        return out.length() > MAX_ERROR_LEN ? out.substring(0, MAX_ERROR_LEN - 3) + "..." : out;
    }

    /**
     * Writes the JSON report to {@code outPath}, creating parent directories as needed.
     */
    public static long writeReportFile(Path outPath, JsonObject report) throws IOException {
        Path parent = outPath.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        String json = PRETTY_GSON.toJson(report);
        Files.writeString(outPath, json, StandardCharsets.UTF_8);
        return Files.size(outPath);
    }

    /**
     * Builds either the full report (when {@code limit == Integer.MAX_VALUE}) or a concise summary
     * capped at {@code limit} entries per bucket.
     */
    public static JsonObject buildReportJson(
            Collector c,
            boolean inWorld,
            long elapsedMs,
            Path reportPath,
            long reportBytes,
            int limit
    ) {
        JsonObject root = new JsonObject();
        root.addProperty("inWorld", inWorld);
        root.addProperty("elapsedMs", elapsedMs);
        root.addProperty("reportPath", reportPath != null ? reportPath.toString() : "");
        if (reportBytes > 0L) {
            root.addProperty("reportBytes", reportBytes);
        }

        root.addProperty("totalRegistryItems", c.totalRegistryItems);
        root.addProperty("totalCreativeStacksScanned", c.totalCreativeStacksScanned);
        root.addProperty("uniqueCreativeVariantsAudited", c.uniqueCreativeVariantsAudited);
        root.addProperty("totalAudited", c.totalAudited);

        root.addProperty("missingModelCount", c.missingModels.size());
        root.addProperty("emptyModelCount", c.emptyModels.size());
        root.addProperty("modelErrorCount", c.modelErrors.size());
        root.addProperty("tooltipErrorCount", c.tooltipErrors.size());
        root.addProperty("attributeErrorCount", c.attributeErrors.size());
        root.addProperty("hoverNameErrorCount", c.hoverNameErrors.size());
        root.addProperty("rawNameCount", c.rawNames.size());
        root.addProperty("totalIssues", c.totalIssues());

        int nsLimit = limit == Integer.MAX_VALUE ? Integer.MAX_VALUE : TOP_NAMESPACES_LIMIT;
        root.add("byNamespace", buildNamespaceSummary(c.byNamespace, nsLimit));

        root.add("missingModels", sliceEntries(c.missingModels, limit));
        root.add("emptyModels", sliceEntries(c.emptyModels, limit));
        root.add("modelErrors", sliceEntries(c.modelErrors, limit));
        root.add("tooltipErrors", sliceEntries(c.tooltipErrors, limit));
        root.add("attributeErrors", sliceEntries(c.attributeErrors, limit));
        root.add("hoverNameErrors", sliceEntries(c.hoverNameErrors, limit));
        root.add("rawNames", sliceEntries(c.rawNames, limit));
        return root;
    }

    private static JsonArray sliceEntries(List<JsonObject> list, int limit) {
        JsonArray arr = new JsonArray();
        int n = Math.min(list.size(), limit);
        for (int i = 0; i < n; i++) {
            arr.add(list.get(i));
        }
        return arr;
    }

    private static JsonArray buildNamespaceSummary(Map<String, NamespaceCounts> map, int limit) {
        List<Map.Entry<String, NamespaceCounts>> sorted = map.entrySet().stream()
                .sorted(Comparator.<Map.Entry<String, NamespaceCounts>>comparingInt(e -> e.getValue().total()).reversed()
                        .thenComparing(Map.Entry::getKey))
                .limit(limit)
                .toList();
        JsonArray arr = new JsonArray();
        for (Map.Entry<String, NamespaceCounts> entry : sorted) {
            NamespaceCounts nc = entry.getValue();
            JsonObject o = new JsonObject();
            o.addProperty("namespace", entry.getKey());
            o.addProperty("total", nc.total());
            if (nc.missingModels > 0) o.addProperty("missingModels", nc.missingModels);
            if (nc.emptyModels > 0) o.addProperty("emptyModels", nc.emptyModels);
            if (nc.modelErrors > 0) o.addProperty("modelErrors", nc.modelErrors);
            if (nc.tooltipErrors > 0) o.addProperty("tooltipErrors", nc.tooltipErrors);
            if (nc.attributeErrors > 0) o.addProperty("attributeErrors", nc.attributeErrors);
            if (nc.hoverNameErrors > 0) o.addProperty("hoverNameErrors", nc.hoverNameErrors);
            if (nc.rawNames > 0) o.addProperty("rawNames", nc.rawNames);
            arr.add(o);
        }
        return arr;
    }

    public static final class NamespaceCounts {
        int missingModels;
        int emptyModels;
        int modelErrors;
        int tooltipErrors;
        int attributeErrors;
        int hoverNameErrors;
        int rawNames;

        int total() {
            return missingModels + emptyModels + modelErrors
                    + tooltipErrors + attributeErrors + hoverNameErrors + rawNames;
        }
    }

    public static final class Collector {
        public int totalRegistryItems;
        public int totalCreativeStacksScanned;
        public int uniqueCreativeVariantsAudited;
        public int totalAudited;

        final List<JsonObject> missingModels = new ArrayList<>();
        final List<JsonObject> emptyModels = new ArrayList<>();
        final List<JsonObject> modelErrors = new ArrayList<>();
        final List<JsonObject> tooltipErrors = new ArrayList<>();
        final List<JsonObject> attributeErrors = new ArrayList<>();
        final List<JsonObject> hoverNameErrors = new ArrayList<>();
        final List<JsonObject> rawNames = new ArrayList<>();
        final Map<String, NamespaceCounts> byNamespace = new HashMap<>();

        private NamespaceCounts ns(String namespace) {
            return byNamespace.computeIfAbsent(Objects.requireNonNullElse(namespace, "unknown"), k -> new NamespaceCounts());
        }

        public void addMissingModel(String id, String namespace, String source, String modelId, String reason) {
            JsonObject o = baseEntry(id, source);
            if (modelId != null && !modelId.isEmpty()) o.addProperty("modelId", modelId);
            o.addProperty("reason", reason);
            missingModels.add(o);
            ns(namespace).missingModels++;
        }

        public void addEmptyModel(String id, String namespace, String source, String modelId) {
            JsonObject o = baseEntry(id, source);
            if (modelId != null && !modelId.isEmpty()) o.addProperty("modelId", modelId);
            emptyModels.add(o);
            ns(namespace).emptyModels++;
        }

        public void addModelError(String id, String namespace, String source, String modelId, String error) {
            JsonObject o = baseEntry(id, source);
            if (modelId != null && !modelId.isEmpty()) o.addProperty("modelId", modelId);
            o.addProperty("error", error);
            modelErrors.add(o);
            ns(namespace).modelErrors++;
        }

        public void addTooltipError(String id, String namespace, String source, String error) {
            JsonObject o = baseEntry(id, source);
            o.addProperty("error", error);
            tooltipErrors.add(o);
            ns(namespace).tooltipErrors++;
        }

        public void addAttributeError(String id, String namespace, String source, String error) {
            JsonObject o = baseEntry(id, source);
            o.addProperty("error", error);
            attributeErrors.add(o);
            ns(namespace).attributeErrors++;
        }

        public void addHoverNameError(String id, String namespace, String source, String error) {
            JsonObject o = baseEntry(id, source);
            o.addProperty("error", error);
            hoverNameErrors.add(o);
            ns(namespace).hoverNameErrors++;
        }

        public void addRawName(String id, String namespace, String source, String name) {
            JsonObject o = baseEntry(id, source);
            o.addProperty("name", name);
            rawNames.add(o);
            ns(namespace).rawNames++;
        }

        public int totalIssues() {
            return missingModels.size() + emptyModels.size() + modelErrors.size()
                    + tooltipErrors.size() + attributeErrors.size()
                    + hoverNameErrors.size() + rawNames.size();
        }

        private static JsonObject baseEntry(String id, String source) {
            JsonObject o = new JsonObject();
            o.addProperty("id", id);
            if (source != null && !"registry".equals(source)) {
                o.addProperty("source", source);
            }
            return o;
        }
    }
}
