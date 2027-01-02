package com.oalgocraft.mind.core;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.player.LocalPlayer;

/**
 * Declarative JSON macro runner executing sequences of RPC calls as a cancellable multi-tick {@link MindTask}.
 * Supports {@code ${var}} interpolation (including dot-paths and saved step outputs), nested {@code repeat} loops,
 * {@code waitTicks}, {@code waitUntil} conditions, retries, and {@code onError} policies ({@code stop|skip|retry}).
 */
public final class MacroScriptRunner {
    public static final String TASK_TYPE = "macro";
    public static final int DEFAULT_TIMEOUT_TICKS = 200;
    public static final int MAX_TIMEOUT_TICKS = 24_000;
    public static final int MAX_REPEAT = 1_000;
    public static final int MAX_RETRIES = 20;
    public static final int MAX_TOTAL_STEPS = 10_000;
    public static final int MAX_NESTING_DEPTH = 16;
    private static final int DEFAULT_RPC_POLL_INTERVAL_TICKS = 5;

    private static final AtomicLong ID_SEQ = new AtomicLong(1);

    private final MindContext context;

    public MacroScriptRunner() {
        this(MindContext.get(), true);
    }

    public MacroScriptRunner(MindContext context, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        if (registerInContext) {
            register();
        }
    }

    /** Registers this service and {@code macro.*} RPC handlers in the bound {@link MindContext}. */
    public void register() {
        context.registerService(MacroScriptRunner.class, this);
        context.registerRpc("macro.run", this::rpcRun);
        context.registerRpc("macro.status", this::rpcStatus);
        context.registerRpc("macro.cancel", this::rpcCancel);
    }

    /** Builds a {@link MacroTask} without submitting it to {@link TaskManager}. */
    public MacroTask createTask(JsonObject script) {
        ScriptSpec spec = parseScript(script);
        String id = nextTaskId(spec.name);
        return new MacroTask(id, spec, context);
    }

    /** Parses, wraps, and submits a macro script to the registered {@link TaskManager}. */
    public String run(JsonObject script) {
        return run(script, JsonUtil.getBool(script, "replaceSameType", false));
    }

    /** Parses, wraps, and submits a macro script to the registered {@link TaskManager}. */
    public String run(JsonObject script, boolean replaceSameType) {
        TaskManager tm = context.findService(TaskManager.class)
                .orElseThrow(() -> new IllegalStateException("TaskManager not registered in MindContext"));
        MacroTask task = createTask(script);
        return tm.submit(task, replaceSameType);
    }

    private JsonObject rpcRun(JsonObject params) {
        if (params == null) {
            return JsonUtil.err("INVALID_PARAMS", "Macro script JSON object required");
        }
        JsonObject script = unwrapScript(params);
        boolean replaceSameType = JsonUtil.getBool(params, "replaceSameType",
                JsonUtil.getBool(script, "replaceSameType", false));

        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("SERVICE_UNAVAILABLE", "TaskManager is not registered");
        }

        MacroTask task;
        try {
            task = createTask(script);
        } catch (IllegalArgumentException e) {
            return JsonUtil.err("INVALID_PARAMS", e.getMessage());
        }

        String id = tmOpt.get().submit(task, replaceSameType);
        JsonObject out = JsonUtil.ok();
        out.addProperty("id", id);
        out.addProperty("taskId", id);
        out.addProperty("name", task.spec.name);
        out.addProperty("type", TASK_TYPE);
        out.addProperty("totalSteps", task.spec.totalSteps);
        out.addProperty("status", task.status().name());
        return out;
    }

    private JsonObject rpcStatus(JsonObject params) {
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("SERVICE_UNAVAILABLE", "TaskManager is not registered");
        }
        TaskManager tm = tmOpt.get();
        String id = JsonUtil.getString(params, "id", "").trim();
        if (!id.isEmpty()) {
            Optional<JsonObject> summary = tm.getSummary(id);
            if (summary.isEmpty()) {
                return JsonUtil.err("NOT_FOUND", "Macro task not found: " + id);
            }
            JsonObject out = JsonUtil.ok();
            out.add("task", summary.get());
            return out;
        }

        boolean includeDone = JsonUtil.getBool(params, "includeDone", true);
        JsonArray macros = new JsonArray();
        int activeMacros = 0;
        for (JsonObject s : tm.listSummaries(includeDone)) {
            if (!TASK_TYPE.equals(JsonUtil.getString(s, "type", ""))) {
                continue;
            }
            String st = JsonUtil.getString(s, "status", "");
            if ("PENDING".equals(st) || "RUNNING".equals(st)) {
                activeMacros++;
            }
            macros.add(s);
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("activeCount", activeMacros);
        out.addProperty("count", macros.size());
        out.add("macros", macros);
        return out;
    }

    private JsonObject rpcCancel(JsonObject params) {
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return JsonUtil.err("SERVICE_UNAVAILABLE", "TaskManager is not registered");
        }
        TaskManager tm = tmOpt.get();
        String id = JsonUtil.getString(params, "id", "").trim();
        if (id.isEmpty()) {
            int cancelled = tm.cancelByType(TASK_TYPE);
            JsonObject out = JsonUtil.ok();
            out.addProperty("cancelledCount", cancelled);
            return out;
        }
        Optional<JsonObject> summary = tm.getSummary(id);
        if (summary.isEmpty()) {
            return JsonUtil.err("NOT_FOUND", "Macro task not found: " + id);
        }
        if (!TASK_TYPE.equals(JsonUtil.getString(summary.get(), "type", ""))) {
            return JsonUtil.err("INVALID_PARAMS", "Task is not a macro: " + id);
        }
        boolean cancelled = tm.cancel(id);
        JsonObject out = JsonUtil.ok();
        out.addProperty("id", id);
        out.addProperty("cancelled", cancelled);
        tm.getSummary(id).ifPresent(s -> {
            out.addProperty("status", JsonUtil.getString(s, "status", ""));
            out.add("task", s);
        });
        return out;
    }

    private static JsonObject unwrapScript(JsonObject params) {
        if (params.has("script") && params.get("script").isJsonObject()) {
            JsonObject inner = params.getAsJsonObject("script").deepCopy();
            if (!inner.has("name") && params.has("name")) {
                inner.add("name", params.get("name"));
            }
            if (!inner.has("vars") && !inner.has("variables")) {
                if (params.has("vars")) {
                    inner.add("vars", params.get("vars"));
                } else if (params.has("variables")) {
                    inner.add("variables", params.get("variables"));
                }
            }
            return inner;
        }
        return params;
    }

    private static String nextTaskId(String name) {
        StringBuilder slug = new StringBuilder(24);
        boolean lastDash = true;
        if (name != null) {
            for (int i = 0; i < name.length() && slug.length() < 24; i++) {
                char c = name.charAt(i);
                if (c >= 'A' && c <= 'Z') {
                    c = (char) (c + ('a' - 'A'));
                }
                if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                    slug.append(c);
                    lastDash = false;
                } else if (!lastDash) {
                    slug.append('-');
                    lastDash = true;
                }
            }
        }
        while (!slug.isEmpty() && slug.charAt(slug.length() - 1) == '-') {
            slug.setLength(slug.length() - 1);
        }
        String cleanSlug = slug.isEmpty() ? "script" : slug.toString();
        return "macro-" + cleanSlug + "-" + ID_SEQ.getAndIncrement();
    }

    /** Parses and validates a declarative macro script JSON object. */
    public static ScriptSpec parseScript(JsonObject script) {
        if (script == null) {
            throw new IllegalArgumentException("Macro script must not be null");
        }
        if (!script.has("steps") || !script.get("steps").isJsonArray()) {
            throw new IllegalArgumentException("Macro script requires a 'steps' array");
        }
        String name = JsonUtil.getString(script, "name", "macro").trim();
        if (name.isEmpty()) {
            name = "macro";
        }
        int repeat = clampInt(JsonUtil.getInt(script, "repeat", 1), 1, MAX_REPEAT, "repeat");
        int defaultTimeout = clampInt(
                JsonUtil.getInt(script, "defaultTimeoutTicks", DEFAULT_TIMEOUT_TICKS),
                1, MAX_TIMEOUT_TICKS, "defaultTimeoutTicks");

        Map<String, JsonElement> initialVars = new HashMap<>();
        JsonObject varsObj = null;
        if (script.has("vars") && script.get("vars").isJsonObject()) {
            varsObj = script.getAsJsonObject("vars");
        } else if (script.has("variables") && script.get("variables").isJsonObject()) {
            varsObj = script.getAsJsonObject("variables");
        }
        if (varsObj != null) {
            for (var e : varsObj.entrySet()) {
                initialVars.put(e.getKey(), e.getValue().deepCopy());
            }
        }

        List<StepSpec> steps = parseSteps(script.getAsJsonArray("steps"), defaultTimeout, 0);
        if (steps.isEmpty()) {
            throw new IllegalArgumentException("Macro script 'steps' array must not be empty");
        }
        long perIter = countLeafSteps(steps);
        long total = perIter * repeat;
        if (total <= 0) {
            throw new IllegalArgumentException("Macro script has no executable steps");
        }
        if (total > MAX_TOTAL_STEPS) {
            throw new IllegalArgumentException(
                    "Expanded macro step count " + total + " exceeds limit " + MAX_TOTAL_STEPS);
        }
        return new ScriptSpec(name, repeat, defaultTimeout, initialVars, steps, (int) total);
    }

    private static List<StepSpec> parseSteps(JsonArray arr, int defaultTimeout, int depth) {
        if (depth > MAX_NESTING_DEPTH) {
            throw new IllegalArgumentException("Macro step nesting exceeds max depth " + MAX_NESTING_DEPTH);
        }
        List<StepSpec> list = new ArrayList<>(arr.size());
        for (int i = 0; i < arr.size(); i++) {
            JsonElement el = arr.get(i);
            if (!el.isJsonObject()) {
                throw new IllegalArgumentException("Step " + i + " must be a JSON object");
            }
            list.add(parseStep(el.getAsJsonObject(), i, defaultTimeout, depth));
        }
        return list;
    }

    private static StepSpec parseStep(JsonObject obj, int idx, int defaultTimeout, int depth) {
        String stepName = JsonUtil.getString(obj, "name", "").trim();
        String method = JsonUtil.getString(obj, "method", "").trim();
        JsonObject params = (obj.has("params") && obj.get("params").isJsonObject())
                ? obj.getAsJsonObject("params").deepCopy()
                : new JsonObject();
        int waitTicks = clampInt(JsonUtil.getInt(obj, "waitTicks", 0), 0, MAX_TIMEOUT_TICKS, "waitTicks");
        int retryDelayTicks = clampInt(
                JsonUtil.getInt(obj, "retryDelayTicks", 0), 0, MAX_TIMEOUT_TICKS, "retryDelayTicks");
        int repeat = clampInt(JsonUtil.getInt(obj, "repeat", 1), 1, MAX_REPEAT, "repeat");

        String onErrorRaw = JsonUtil.getString(obj, "onError", "stop").trim().toLowerCase(Locale.ROOT);
        OnError onError = switch (onErrorRaw) {
            case "stop" -> OnError.STOP;
            case "skip" -> OnError.SKIP;
            case "retry" -> OnError.RETRY;
            default -> throw new IllegalArgumentException(
                    "Invalid onError policy at step " + idx + ": " + onErrorRaw + " (expected stop|skip|retry)");
        };

        boolean hasExplicitRetry = obj.has("retry") && !obj.get("retry").isJsonNull();
        int retries = hasExplicitRetry
                ? clampInt(JsonUtil.getInt(obj, "retry", 0), 0, MAX_RETRIES, "retry")
                : (onError == OnError.RETRY ? 1 : 0);

        List<JsonObject> waitConditions = new ArrayList<>();
        int waitTimeout = clampInt(
                JsonUtil.getInt(obj, "timeoutTicks", defaultTimeout),
                1, MAX_TIMEOUT_TICKS, "timeoutTicks");
        if (obj.has("waitUntil") && !obj.get("waitUntil").isJsonNull()) {
            JsonElement wu = obj.get("waitUntil");
            if (wu.isJsonObject()) {
                JsonObject cond = wu.getAsJsonObject().deepCopy();
                if (cond.has("timeoutTicks")) {
                    waitTimeout = clampInt(
                            JsonUtil.getInt(cond, "timeoutTicks", waitTimeout),
                            1, MAX_TIMEOUT_TICKS, "waitUntil.timeoutTicks");
                }
                waitConditions.add(cond);
            } else if (wu.isJsonArray()) {
                for (JsonElement c : wu.getAsJsonArray()) {
                    if (!c.isJsonObject()) {
                        throw new IllegalArgumentException("waitUntil entries must be JSON objects at step " + idx);
                    }
                    JsonObject cond = c.getAsJsonObject().deepCopy();
                    if (cond.has("timeoutTicks")) {
                        waitTimeout = clampInt(
                                JsonUtil.getInt(cond, "timeoutTicks", waitTimeout),
                                1, MAX_TIMEOUT_TICKS, "waitUntil.timeoutTicks");
                    }
                    waitConditions.add(cond);
                }
            } else {
                throw new IllegalArgumentException("waitUntil must be an object or array at step " + idx);
            }
        }

        List<StepSpec> nested = List.of();
        if (obj.has("steps") && obj.get("steps").isJsonArray()) {
            nested = parseSteps(obj.getAsJsonArray("steps"), defaultTimeout, depth + 1);
            if (nested.isEmpty()) {
                throw new IllegalArgumentException("Nested 'steps' at step " + idx + " must not be empty");
            }
        }

        String saveAs = JsonUtil.getString(obj, "saveAs", "").trim();
        return new StepSpec(stepName, method, params, waitTicks, waitConditions, waitTimeout,
                retries, retryDelayTicks, onError, repeat, saveAs, nested);
    }

    private static long countLeafSteps(List<StepSpec> steps) {
        long sum = 0;
        for (StepSpec s : steps) {
            if (!s.nestedSteps.isEmpty()) {
                sum += countLeafSteps(s.nestedSteps) * s.repeat;
            } else {
                sum += s.repeat;
            }
            if (sum > MAX_TOTAL_STEPS) {
                return sum;
            }
        }
        return sum;
    }

    private static int clampInt(int value, int min, int max, String field) {
        if (value < min || value > max) {
            throw new IllegalArgumentException(
                    "Parameter '" + field + "' value " + value + " out of range [" + min + ", " + max + "]");
        }
        return value;
    }

    /**
     * Recursively substitutes {@code ${var}} placeholders across strings, objects, and arrays.
     * When a string consists solely of one placeholder, the resolved variable's native JSON type is preserved.
     */
    public static JsonElement interpolate(JsonElement template, Map<String, JsonElement> vars) {
        if (template == null || template.isJsonNull()) {
            return JsonNull.INSTANCE;
        }
        if (template.isJsonPrimitive()) {
            JsonPrimitive prim = template.getAsJsonPrimitive();
            if (!prim.isString()) {
                return prim;
            }
            String s = prim.getAsString();
            int idx = s.indexOf("${");
            if (idx < 0 || vars == null || vars.isEmpty()) {
                return prim;
            }
            int len = s.length();
            if (idx == 0 && len > 3 && s.charAt(len - 1) == '}' && isAllVarChars(s, 2, len - 1)) {
                JsonElement resolved = resolveVariable(s.substring(2, len - 1), vars);
                return resolved != null ? resolved.deepCopy() : prim;
            }
            String replaced = interpolateString(s, vars);
            return replaced.equals(s) ? prim : new JsonPrimitive(replaced);
        }
        if (template.isJsonArray()) {
            JsonArray src = template.getAsJsonArray();
            JsonArray out = new JsonArray(src.size());
            for (int i = 0; i < src.size(); i++) {
                out.add(interpolate(src.get(i), vars));
            }
            return out;
        }
        JsonObject out = new JsonObject();
        for (var e : template.getAsJsonObject().entrySet()) {
            out.add(e.getKey(), interpolate(e.getValue(), vars));
        }
        return out;
    }

    /** Substitutes {@code ${var}} placeholders inside a string, leaving unknown variables intact. */
    public static String interpolateString(String input, Map<String, JsonElement> vars) {
        if (input == null || input.isEmpty()) {
            return "";
        }
        if (vars == null || vars.isEmpty()) {
            return input;
        }
        int first = input.indexOf("${");
        if (first < 0) {
            return input;
        }
        int len = input.length();
        StringBuilder sb = null;
        int pos = 0;
        int open = first;
        while (open >= 0) {
            int j = open + 2;
            while (j < len && isVarChar(input.charAt(j))) {
                j++;
            }
            if (j > open + 2 && j < len && input.charAt(j) == '}') {
                String varPath = input.substring(open + 2, j);
                JsonElement resolved = resolveVariable(varPath, vars);
                if (resolved != null) {
                    if (sb == null) {
                        sb = new StringBuilder(len + 16);
                    }
                    if (open > pos) {
                        sb.append(input, pos, open);
                    }
                    sb.append(elementToString(resolved));
                    pos = j + 1;
                }
                open = input.indexOf("${", j + 1);
            } else {
                open = input.indexOf("${", open + 2);
            }
        }
        if (sb == null) {
            return input;
        }
        if (pos < len) {
            sb.append(input, pos, len);
        }
        return sb.toString();
    }

    private static boolean isVarChar(char c) {
        return (c >= 'a' && c <= 'z')
                || (c >= 'A' && c <= 'Z')
                || (c >= '0' && c <= '9')
                || c == '_' || c == '.' || c == '-';
    }

    private static boolean isAllVarChars(String s, int start, int end) {
        for (int i = start; i < end; i++) {
            if (!isVarChar(s.charAt(i))) {
                return false;
            }
        }
        return end > start;
    }

    private static boolean containsPlaceholder(JsonElement el) {
        if (el == null || el.isJsonNull()) {
            return false;
        }
        if (el.isJsonPrimitive()) {
            JsonPrimitive prim = el.getAsJsonPrimitive();
            return prim.isString() && prim.getAsString().indexOf("${") >= 0;
        }
        if (el.isJsonArray()) {
            JsonArray arr = el.getAsJsonArray();
            for (int i = 0; i < arr.size(); i++) {
                if (containsPlaceholder(arr.get(i))) {
                    return true;
                }
            }
            return false;
        }
        for (var e : el.getAsJsonObject().entrySet()) {
            if (containsPlaceholder(e.getValue())) {
                return true;
            }
        }
        return false;
    }

    /** Looks up a variable key or dot-path (e.g. {@code stepOut.taskId}) in {@code vars}. */
    public static JsonElement resolveVariable(String path, Map<String, JsonElement> vars) {
        if (path == null || path.isEmpty() || vars == null) {
            return null;
        }
        JsonElement exact = vars.get(path);
        if (exact != null) {
            return exact;
        }
        int dot = path.indexOf('.');
        if (dot <= 0) {
            return null;
        }
        JsonElement root = vars.get(path.substring(0, dot));
        if (root == null) {
            return null;
        }
        return extractDotPath(root, path.substring(dot + 1));
    }

    /** Extracts a nested value from a {@link JsonElement} using dot-separated object keys or array indices. */
    public static JsonElement extractDotPath(JsonElement root, String dotPath) {
        if (root == null || dotPath == null || dotPath.isBlank()) {
            return root;
        }
        int len = dotPath.length();
        while (len > 0 && dotPath.charAt(len - 1) == '.') {
            len--;
        }
        if (len == 0) {
            return root;
        }
        JsonElement cur = root;
        int start = 0;
        while (start < len) {
            if (cur == null || cur.isJsonNull()) {
                return null;
            }
            int dot = dotPath.indexOf('.', start);
            int end = (dot < 0 || dot >= len) ? len : dot;
            if (cur.isJsonObject()) {
                JsonObject obj = cur.getAsJsonObject();
                String seg = (start == 0 && end == dotPath.length()) ? dotPath : dotPath.substring(start, end);
                if (!obj.has(seg)) {
                    return null;
                }
                cur = obj.get(seg);
            } else if (cur.isJsonArray()) {
                int idx = parseNonNegativeInt(dotPath, start, end);
                if (idx < 0) {
                    return null;
                }
                JsonArray arr = cur.getAsJsonArray();
                if (idx >= arr.size()) {
                    return null;
                }
                cur = arr.get(idx);
            } else {
                return null;
            }
            start = end + 1;
        }
        return cur;
    }

    private static int parseNonNegativeInt(String s, int start, int end) {
        if (start >= end || (end - start) > 10) {
            return -1;
        }
        long val = 0L;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return -1;
            }
            val = val * 10L + (c - '0');
            if (val > Integer.MAX_VALUE) {
                return -1;
            }
        }
        return (int) val;
    }

    /**
     * Evaluates a single {@code waitUntil} condition safely against Minecraft state, {@link TaskManager},
     * or an RPC endpoint. Safe to call with {@code mc == null} in unit tests.
     */
    public static boolean evaluateCondition(
            JsonObject rawCond,
            Minecraft mc,
            MindContext context,
            Map<String, JsonElement> vars) {
        return evaluateConditionInternal(rawCond, mc, context, vars, false);
    }

    private static boolean evaluateConditionInternal(
            JsonObject rawCond,
            Minecraft mc,
            MindContext context,
            Map<String, JsonElement> vars,
            boolean skipInterpolation) {
        if (rawCond == null) {
            return true;
        }
        JsonObject cond = skipInterpolation ? rawCond : interpolate(rawCond, vars).getAsJsonObject();
        String type = JsonUtil.getString(cond, "type", "").trim().toLowerCase(Locale.ROOT);
        boolean negate = JsonUtil.getBool(cond, "negate", JsonUtil.getBool(cond, "not", false));

        boolean result = switch (type) {
            case "screen_open" -> checkScreenOpen(cond, mc);
            case "screen_closed" -> !checkScreenOpen(cond, mc);
            case "player_near" -> checkPlayerNear(cond, mc);
            case "health_below" -> checkHealth(cond, mc, true);
            case "health_above" -> checkHealth(cond, mc, false);
            case "food_below" -> checkFood(cond, mc, true);
            case "food_above" -> checkFood(cond, mc, false);
            case "in_world" -> mc != null && mc.player != null && mc.level != null;
            case "not_paused" -> mc != null && !mc.isPaused();
            case "task_done" -> checkTaskStatus(cond, context, false);
            case "task_succeeded" -> checkTaskStatus(cond, context, true);
            case "rpc_match" -> checkRpcMatch(cond, context);
            case "var_equals" -> checkVarEquals(cond, vars);
            case "always" -> true;
            default -> false;
        };
        return negate ? !result : result;
    }

    private static boolean checkScreenOpen(JsonObject cond, Minecraft mc) {
        if (mc == null || mc.gui == null) {
            return false;
        }
        Screen screen = mc.gui.screen();
        if (screen == null) {
            return false;
        }
        String needle = JsonUtil.getString(cond, "screen",
                JsonUtil.getString(cond, "classContains",
                        JsonUtil.getString(cond, "name", ""))).trim();
        if (needle.isEmpty()) {
            return true;
        }
        String lower = needle.toLowerCase(Locale.ROOT);
        String simpleName = screen.getClass().getSimpleName().toLowerCase(Locale.ROOT);
        String fullName = screen.getClass().getName().toLowerCase(Locale.ROOT);
        String title = "";
        try {
            if (screen.getTitle() != null) {
                title = screen.getTitle().getString().toLowerCase(Locale.ROOT);
            }
        } catch (Throwable ignored) {
            title = "";
        }
        return simpleName.contains(lower) || fullName.contains(lower) || title.contains(lower);
    }

    private static boolean checkPlayerNear(JsonObject cond, Minecraft mc) {
        if (mc == null || mc.player == null) {
            return false;
        }
        LocalPlayer p = mc.player;
        double tx = JsonUtil.getDouble(cond, "x", p.getX());
        double ty = JsonUtil.getDouble(cond, "y", p.getY());
        double tz = JsonUtil.getDouble(cond, "z", p.getZ());
        double radius = Math.max(0.0, JsonUtil.getDouble(cond, "radius", 2.0));
        double dx = p.getX() - tx;
        double dy = p.getY() - ty;
        double dz = p.getZ() - tz;
        return (dx * dx + dy * dy + dz * dz) <= (radius * radius);
    }

    private static boolean checkHealth(JsonObject cond, Minecraft mc, boolean below) {
        if (mc == null || mc.player == null) {
            return false;
        }
        double threshold = JsonUtil.getDouble(cond, "value",
                JsonUtil.getDouble(cond, "threshold",
                        JsonUtil.getDouble(cond, "health", 10.0)));
        boolean inclusive = JsonUtil.getBool(cond, "inclusive", false);
        double hp = mc.player.getHealth();
        if (below) {
            return inclusive ? hp <= threshold : hp < threshold;
        }
        return inclusive ? hp >= threshold : hp > threshold;
    }

    private static boolean checkFood(JsonObject cond, Minecraft mc, boolean below) {
        if (mc == null || mc.player == null || mc.player.getFoodData() == null) {
            return false;
        }
        double threshold = JsonUtil.getDouble(cond, "value",
                JsonUtil.getDouble(cond, "threshold", 10.0));
        boolean inclusive = JsonUtil.getBool(cond, "inclusive", false);
        int food = mc.player.getFoodData().getFoodLevel();
        if (below) {
            return inclusive ? food <= threshold : food < threshold;
        }
        return inclusive ? food >= threshold : food > threshold;
    }

    private static boolean checkTaskStatus(JsonObject cond, MindContext context, boolean requireSucceeded) {
        if (context == null) {
            return false;
        }
        String taskId = JsonUtil.getString(cond, "id", JsonUtil.getString(cond, "taskId", "")).trim();
        if (taskId.isEmpty()) {
            return false;
        }
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isEmpty()) {
            return false;
        }
        Optional<MindTask> taskOpt = tmOpt.get().get(taskId);
        if (taskOpt.isEmpty()) {
            return false;
        }
        MindTask.Status st = taskOpt.get().status();
        if (requireSucceeded) {
            return st == MindTask.Status.SUCCEEDED;
        }
        return st == MindTask.Status.SUCCEEDED
                || st == MindTask.Status.FAILED
                || st == MindTask.Status.CANCELLED;
    }

    private static boolean checkRpcMatch(JsonObject cond, MindContext context) {
        if (context == null) {
            return false;
        }
        String method = JsonUtil.getString(cond, "method", "").trim();
        if (method.isEmpty()) {
            return false;
        }
        Optional<RpcHandler> handlerOpt = context.getRpc(method);
        if (handlerOpt.isEmpty()) {
            return false;
        }
        JsonObject params = (cond.has("params") && cond.get("params").isJsonObject())
                ? cond.getAsJsonObject("params")
                : new JsonObject();
        JsonObject res;
        try {
            res = handlerOpt.get().handle(params);
        } catch (Throwable t) {
            return false;
        }
        if (res == null) {
            return false;
        }
        String path = JsonUtil.getString(cond, "path", "ok");
        JsonElement actual = extractDotPath(res, path);
        return matchValue(actual, cond);
    }

    private static boolean checkVarEquals(JsonObject cond, Map<String, JsonElement> vars) {
        String key = JsonUtil.getString(cond, "var", JsonUtil.getString(cond, "path", "")).trim();
        if (key.isEmpty()) {
            return false;
        }
        JsonElement actual = resolveVariable(key, vars);
        return matchValue(actual, cond);
    }

    private static boolean matchValue(JsonElement actual, JsonObject cond) {
        if (cond.has("equals")) {
            return jsonEquals(actual, cond.get("equals"));
        }
        if (cond.has("contains") && actual != null && !actual.isJsonNull()) {
            return elementToString(actual).toLowerCase(Locale.ROOT)
                    .contains(elementToString(cond.get("contains")).toLowerCase(Locale.ROOT));
        }
        if (cond.has("min") || cond.has("max")) {
            if (actual == null || !actual.isJsonPrimitive() || !actual.getAsJsonPrimitive().isNumber()) {
                return false;
            }
            double val = actual.getAsDouble();
            if (cond.has("min") && val < JsonUtil.getDouble(cond, "min", Double.NEGATIVE_INFINITY)) {
                return false;
            }
            if (cond.has("max") && val > JsonUtil.getDouble(cond, "max", Double.POSITIVE_INFINITY)) {
                return false;
            }
            return true;
        }
        if (actual == null || actual.isJsonNull()) {
            return false;
        }
        if (actual.isJsonPrimitive()) {
            JsonPrimitive p = actual.getAsJsonPrimitive();
            if (p.isBoolean()) {
                return p.getAsBoolean();
            }
            if (p.isNumber()) {
                return p.getAsDouble() != 0.0;
            }
            return !p.getAsString().isEmpty();
        }
        return true;
    }

    private static boolean jsonEquals(JsonElement a, JsonElement b) {
        if (a == null || a.isJsonNull()) {
            return b == null || b.isJsonNull();
        }
        if (b == null || b.isJsonNull()) {
            return false;
        }
        if (a.isJsonPrimitive() && b.isJsonPrimitive()) {
            JsonPrimitive pa = a.getAsJsonPrimitive();
            JsonPrimitive pb = b.getAsJsonPrimitive();
            if (pa.isNumber() && pb.isNumber()) {
                return Double.compare(pa.getAsDouble(), pb.getAsDouble()) == 0;
            }
        }
        return a.equals(b);
    }

    private static String elementToString(JsonElement el) {
        if (el == null || el.isJsonNull()) {
            return "";
        }
        if (el.isJsonPrimitive()) {
            return el.getAsJsonPrimitive().getAsString();
        }
        return el.toString();
    }

    public enum OnError {
        STOP,
        SKIP,
        RETRY
    }

    public record ScriptSpec(
            String name,
            int repeat,
            int defaultTimeoutTicks,
            Map<String, JsonElement> initialVars,
            List<StepSpec> steps,
            int totalSteps) {
    }

    public record StepSpec(
            String name,
            String method,
            JsonObject params,
            int waitTicks,
            List<JsonObject> waitConditions,
            int waitTimeoutTicks,
            int maxRetries,
            int retryDelayTicks,
            OnError onError,
            int repeat,
            String saveAs,
            List<StepSpec> nestedSteps) {
    }

    private enum Phase {
        NEXT_STEP,
        EXECUTE,
        WAIT_TICKS,
        WAIT_UNTIL,
        RETRY_DELAY
    }

    private static final class LoopFrame {
        final List<StepSpec> steps;
        final int totalIterations;
        int iteration;
        int nextIndex;

        LoopFrame(List<StepSpec> steps, int totalIterations) {
            this.steps = steps;
            this.totalIterations = totalIterations;
        }
    }

    private static final class StepMeta {
        final boolean methodHasVars;
        final boolean paramsHasVars;
        final boolean[] waitCondHasVars;
        final boolean[] waitCondIsRpcMatch;
        final int[] waitCondRpcInterval;
        final boolean anyWaitCondNeedsVars;

        StepMeta(StepSpec step) {
            this.methodHasVars = step.method.indexOf("${") >= 0;
            this.paramsHasVars = containsPlaceholder(step.params);
            int n = step.waitConditions.size();
            this.waitCondHasVars = new boolean[n];
            this.waitCondIsRpcMatch = new boolean[n];
            this.waitCondRpcInterval = new int[n];
            boolean needsVars = false;
            int defaultInterval = Math.min(
                    DEFAULT_RPC_POLL_INTERVAL_TICKS,
                    Math.max(1, step.waitTimeoutTicks / 2));
            for (int i = 0; i < n; i++) {
                JsonObject cond = step.waitConditions.get(i);
                boolean hasVars = containsPlaceholder(cond);
                this.waitCondHasVars[i] = hasVars;
                String cType = JsonUtil.getString(cond, "type", "").trim().toLowerCase(Locale.ROOT);
                boolean isRpc = "rpc_match".equals(cType);
                this.waitCondIsRpcMatch[i] = isRpc;
                this.waitCondRpcInterval[i] = isRpc
                        ? Math.max(1, JsonUtil.getInt(cond, "evalIntervalTicks", defaultInterval))
                        : 1;
                if (hasVars || "var_equals".equals(cType)) {
                    needsVars = true;
                }
            }
            this.anyWaitCondNeedsVars = needsVars;
        }
    }

    private static void indexStepMeta(List<StepSpec> steps, Map<StepSpec, StepMeta> out) {
        for (StepSpec s : steps) {
            if (!s.nestedSteps.isEmpty()) {
                indexStepMeta(s.nestedSteps, out);
            } else {
                out.put(s, new StepMeta(s));
            }
        }
    }

    /**
     * Non-blocking tick-driven {@link MindTask} executing a parsed {@link ScriptSpec}.
     */
    public static final class MacroTask implements MindTask {
        private final String id;
        private final ScriptSpec spec;
        private final MindContext context;
        private final Object lock = new Object();
        private final AtomicBoolean cancelled = new AtomicBoolean(false);

        private final Deque<LoopFrame> stack = new ArrayDeque<>();
        private final Map<String, JsonElement> vars = new HashMap<>();
        private final IdentityHashMap<StepSpec, StepMeta> stepMetaMap = new IdentityHashMap<>();
        private final JsonArray stepResults = new JsonArray();

        private Map<String, JsonElement> cachedVarSnapshot;
        private boolean varsDirty = true;
        private int snapshotIteration = -1;
        private int snapshotStepIndex = -1;

        private Phase phase = Phase.NEXT_STEP;
        private StepSpec currentStep;
        private StepMeta currentStepMeta;
        private int leafRepeatRemaining;
        private int executedSteps;
        private int succeededSteps;
        private int skippedSteps;
        private int failedSteps;
        private int attempts;
        private int waitRemaining;
        private int waitElapsed;
        private int currentStepTicksWaited;
        private long currentStepStartMs;
        private int currentStepIndex;
        private int currentRootIteration;
        private JsonObject lastStepResult = new JsonObject();
        private String lastStepError = "";
        private long startedAtMs;
        private long finishedAtMs;
        private int totalTicks;

        private volatile Status status = Status.PENDING;
        private volatile String errorMessage = "";

        MacroTask(String id, ScriptSpec spec, MindContext context) {
            this.id = id;
            this.spec = spec;
            this.context = context;
            for (var e : spec.initialVars.entrySet()) {
                this.vars.put(e.getKey(), e.getValue().deepCopy());
            }
            indexStepMeta(spec.steps, this.stepMetaMap);
            this.stack.push(new LoopFrame(spec.steps, spec.repeat));
        }

        @Override
        public String id() {
            return id;
        }

        @Override
        public String type() {
            return TASK_TYPE;
        }

        @Override
        public Status status() {
            return status;
        }

        @Override
        public double progress() {
            synchronized (lock) {
                if (status == Status.SUCCEEDED) {
                    return 1.0;
                }
                if (spec.totalSteps <= 0) {
                    return 0.0;
                }
                return Math.max(0.0, Math.min(1.0, (double) executedSteps / spec.totalSteps));
            }
        }

        @Override
        public void cancel() {
            cancelled.set(true);
            synchronized (lock) {
                if (status == Status.PENDING || status == Status.RUNNING) {
                    status = Status.CANCELLED;
                    if (finishedAtMs == 0L) {
                        finishedAtMs = System.currentTimeMillis();
                    }
                    if (errorMessage.isBlank()) {
                        errorMessage = "Cancelled";
                    }
                }
            }
        }

        @Override
        public String errorMessage() {
            return errorMessage;
        }

        @Override
        public JsonObject resultJson() {
            synchronized (lock) {
                JsonObject o = new JsonObject();
                o.addProperty("name", spec.name);
                o.addProperty("totalSteps", spec.totalSteps);
                o.addProperty("executedSteps", executedSteps);
                o.addProperty("succeededSteps", succeededSteps);
                o.addProperty("skippedSteps", skippedSteps);
                o.addProperty("failedSteps", failedSteps);
                o.addProperty("ticks", totalTicks);
                long end = finishedAtMs > 0L ? finishedAtMs : System.currentTimeMillis();
                long start = startedAtMs > 0L ? startedAtMs : end;
                o.addProperty("durationMs", Math.max(0L, end - start));
                o.add("steps", stepResults.deepCopy());
                return o;
            }
        }

        @Override
        public void tick(Minecraft mc) {
            if (cancelled.get()) {
                cancel();
                return;
            }
            synchronized (lock) {
                if (status == Status.SUCCEEDED || status == Status.FAILED || status == Status.CANCELLED) {
                    return;
                }
                if (status == Status.PENDING) {
                    status = Status.RUNNING;
                    startedAtMs = System.currentTimeMillis();
                }
                totalTicks++;
            }

            // Advance non-blocking phases cleanly within one tick without holding lock during RPC calls.
            while (!cancelled.get()) {
                Phase activePhase;
                StepSpec step;
                StepMeta meta;
                String resolvedMethod = "";
                JsonObject resolvedParams = null;
                Map<String, JsonElement> varSnapshot = null;

                synchronized (lock) {
                    if (status != Status.RUNNING) {
                        return;
                    }
                    activePhase = phase;
                    if (activePhase == Phase.NEXT_STEP) {
                        if (!selectNextLeafLocked()) {
                            status = Status.SUCCEEDED;
                            finishedAtMs = System.currentTimeMillis();
                            return;
                        }
                        phase = Phase.EXECUTE;
                        activePhase = Phase.EXECUTE;
                    }
                    step = currentStep;
                    meta = currentStepMeta;
                    if (activePhase == Phase.EXECUTE) {
                        attempts++;
                        if (attempts == 1) {
                            currentStepStartMs = System.currentTimeMillis();
                            currentStepTicksWaited = 0;
                        }
                        if (meta.methodHasVars || meta.paramsHasVars) {
                            varSnapshot = getOrBuildVarSnapshotLocked();
                        }
                        resolvedMethod = meta.methodHasVars
                                ? interpolateString(step.method, varSnapshot)
                                : step.method;
                        if (meta.paramsHasVars) {
                            resolvedParams = interpolate(step.params, varSnapshot).getAsJsonObject();
                        } else {
                            resolvedParams = step.params.size() == 0 ? new JsonObject() : step.params.deepCopy();
                        }
                    } else if (activePhase == Phase.WAIT_UNTIL && meta.anyWaitCondNeedsVars) {
                        varSnapshot = getOrBuildVarSnapshotLocked();
                    }
                }

                if (activePhase == Phase.RETRY_DELAY) {
                    synchronized (lock) {
                        waitRemaining--;
                        currentStepTicksWaited++;
                        if (waitRemaining <= 0) {
                            phase = Phase.EXECUTE;
                        } else {
                            return;
                        }
                    }
                    continue;
                }

                if (activePhase == Phase.WAIT_TICKS) {
                    synchronized (lock) {
                        waitRemaining--;
                        currentStepTicksWaited++;
                        if (waitRemaining > 0) {
                            return;
                        }
                        if (step.waitConditions.isEmpty()) {
                            completeStepLocked(step, "SUCCEEDED", "");
                            return;
                        }
                        waitElapsed = 0;
                        phase = Phase.WAIT_UNTIL;
                    }
                    continue;
                }

                if (activePhase == Phase.WAIT_UNTIL) {
                    boolean allMet = true;
                    int elapsedSnapshot;
                    synchronized (lock) {
                        elapsedSnapshot = waitElapsed;
                    }
                    List<JsonObject> waitConds = step.waitConditions;
                    for (int i = 0; i < waitConds.size(); i++) {
                        if (meta.waitCondIsRpcMatch[i] && elapsedSnapshot > 0
                                && (elapsedSnapshot % meta.waitCondRpcInterval[i]) != 0) {
                            allMet = false;
                            break;
                        }
                        JsonObject cond = waitConds.get(i);
                        if (!evaluateConditionInternal(cond, mc, context, varSnapshot, !meta.waitCondHasVars[i])) {
                            allMet = false;
                            break;
                        }
                    }
                    if (cancelled.get()) {
                        cancel();
                        return;
                    }
                    synchronized (lock) {
                        if (status != Status.RUNNING) {
                            return;
                        }
                        if (allMet) {
                            completeStepLocked(step, "SUCCEEDED", "");
                            return;
                        }
                        waitElapsed++;
                        currentStepTicksWaited++;
                        if (waitElapsed >= step.waitTimeoutTicks) {
                            handleStepFailureLocked(step, "waitUntil timed out after " + waitElapsed + " ticks");
                        }
                        return;
                    }
                }

                // Phase.EXECUTE
                JsonObject rpcResult = new JsonObject();
                String rpcError = "";
                if (!resolvedMethod.isEmpty()) {
                    Optional<RpcHandler> handlerOpt = context.getRpc(resolvedMethod);
                    if (handlerOpt.isEmpty()) {
                        rpcError = "RPC method not found: " + resolvedMethod;
                    } else {
                        try {
                            JsonObject res = handlerOpt.get().handle(resolvedParams);
                            rpcResult = res != null ? res : new JsonObject();
                            if (rpcResult.has("ok") && rpcResult.get("ok").isJsonPrimitive()
                                    && rpcResult.get("ok").getAsJsonPrimitive().isBoolean()
                                    && !rpcResult.get("ok").getAsBoolean()) {
                                rpcError = JsonUtil.getString(rpcResult, "error",
                                        "RPC returned ok=false: " + resolvedMethod);
                            }
                        } catch (Throwable t) {
                            String msg = t.getMessage();
                            rpcError = t.getClass().getSimpleName()
                                    + (msg != null && !msg.isBlank() ? ": " + msg : "");
                        }
                    }
                }

                if (cancelled.get()) {
                    cancel();
                    return;
                }

                synchronized (lock) {
                    if (status != Status.RUNNING) {
                        return;
                    }
                    // Single owned copy prevents external handler mutation without 3x redundant deep copies.
                    JsonObject ownedResult = rpcResult.size() == 0 ? new JsonObject() : rpcResult.deepCopy();
                    lastStepResult = ownedResult;
                    lastStepError = rpcError;
                    if (!rpcError.isEmpty()) {
                        handleStepFailureLocked(step, rpcError);
                        if (phase == Phase.EXECUTE) {
                            continue;
                        }
                        return;
                    }
                    if (!step.saveAs.isEmpty()) {
                        vars.put(step.saveAs, ownedResult);
                        varsDirty = true;
                    }
                    if (step.waitTicks > 0) {
                        waitRemaining = step.waitTicks;
                        phase = Phase.WAIT_TICKS;
                        return;
                    }
                    if (!step.waitConditions.isEmpty()) {
                        waitElapsed = 0;
                        phase = Phase.WAIT_UNTIL;
                        continue;
                    }
                    completeStepLocked(step, "SUCCEEDED", "");
                    // Yield one tick between consecutive steps so the client tick remains responsive.
                    return;
                }
            }
            if (cancelled.get()) {
                cancel();
            }
        }

        private boolean selectNextLeafLocked() {
            if (currentStep != null && leafRepeatRemaining > 0) {
                leafRepeatRemaining--;
                currentStepIndex = executedSteps;
                resetStepRunStateLocked();
                return true;
            }
            while (!stack.isEmpty()) {
                LoopFrame top = stack.peek();
                if (top.nextIndex >= top.steps.size()) {
                    top.iteration++;
                    if (top.iteration < top.totalIterations) {
                        top.nextIndex = 0;
                    } else {
                        stack.pop();
                    }
                    continue;
                }
                StepSpec next = top.steps.get(top.nextIndex++);
                if (!next.nestedSteps.isEmpty()) {
                    stack.push(new LoopFrame(next.nestedSteps, next.repeat));
                    continue;
                }
                currentStep = next;
                currentStepMeta = stepMetaMap.computeIfAbsent(next, StepMeta::new);
                leafRepeatRemaining = Math.max(0, next.repeat - 1);
                currentRootIteration = rootIterationLocked();
                currentStepIndex = executedSteps;
                resetStepRunStateLocked();
                return true;
            }
            currentStep = null;
            currentStepMeta = null;
            return false;
        }

        private int rootIterationLocked() {
            LoopFrame root = stack.peekLast();
            return root != null ? root.iteration : 0;
        }

        private void resetStepRunStateLocked() {
            attempts = 0;
            waitRemaining = 0;
            waitElapsed = 0;
            currentStepTicksWaited = 0;
            lastStepResult = new JsonObject();
            lastStepError = "";
        }

        private void handleStepFailureLocked(StepSpec step, String error) {
            lastStepError = error;
            if (attempts <= step.maxRetries) {
                if (step.retryDelayTicks > 0) {
                    waitRemaining = step.retryDelayTicks;
                    phase = Phase.RETRY_DELAY;
                } else {
                    phase = Phase.EXECUTE;
                }
                return;
            }
            if (step.onError == OnError.SKIP) {
                completeStepLocked(step, "SKIPPED", error);
                return;
            }
            recordStepResultLocked(step, "FAILED", error);
            executedSteps++;
            failedSteps++;
            status = Status.FAILED;
            finishedAtMs = System.currentTimeMillis();
            errorMessage = "Step " + currentStepIndex
                    + (step.name.isEmpty() ? "" : " (" + step.name + ")")
                    + (step.method.isEmpty() ? "" : " [" + step.method + "]")
                    + " failed: " + error;
        }

        private void completeStepLocked(StepSpec step, String stepStatus, String error) {
            recordStepResultLocked(step, stepStatus, error);
            executedSteps++;
            if ("SKIPPED".equals(stepStatus)) {
                skippedSteps++;
            } else {
                succeededSteps++;
            }
            if (!hasRemainingStepsLocked()) {
                status = Status.SUCCEEDED;
                finishedAtMs = System.currentTimeMillis();
            } else {
                phase = Phase.NEXT_STEP;
            }
        }

        private boolean hasRemainingStepsLocked() {
            if (leafRepeatRemaining > 0) {
                return true;
            }
            for (LoopFrame f : stack) {
                if (f.nextIndex < f.steps.size() || f.iteration + 1 < f.totalIterations) {
                    return true;
                }
            }
            return false;
        }

        private void recordStepResultLocked(StepSpec step, String stepStatus, String error) {
            JsonObject entry = new JsonObject();
            entry.addProperty("index", currentStepIndex);
            entry.addProperty("iteration", currentRootIteration);
            if (!step.name.isEmpty()) {
                entry.addProperty("name", step.name);
            }
            if (!step.method.isEmpty()) {
                entry.addProperty("method", step.method);
            }
            entry.addProperty("status", stepStatus);
            entry.addProperty("attempts", attempts);
            entry.addProperty("ticksWaited", currentStepTicksWaited);
            entry.addProperty("durationMs", Math.max(0L, System.currentTimeMillis() - currentStepStartMs));
            entry.addProperty("error", error != null ? error : "");
            entry.add("result", lastStepResult != null ? lastStepResult : new JsonObject());
            stepResults.add(entry);
        }

        private Map<String, JsonElement> getOrBuildVarSnapshotLocked() {
            if (!varsDirty && cachedVarSnapshot != null
                    && snapshotIteration == currentRootIteration
                    && snapshotStepIndex == currentStepIndex) {
                return cachedVarSnapshot;
            }
            // Values in vars are never mutated after insertion; interpolate() deep-copies resolved elements.
            Map<String, JsonElement> snapshot = new HashMap<>(vars.size() + 4);
            snapshot.putAll(vars);
            snapshot.put("_iteration", new JsonPrimitive(currentRootIteration));
            snapshot.put("_stepIndex", new JsonPrimitive(currentStepIndex));
            cachedVarSnapshot = snapshot;
            snapshotIteration = currentRootIteration;
            snapshotStepIndex = currentStepIndex;
            varsDirty = false;
            return snapshot;
        }
    }
}
