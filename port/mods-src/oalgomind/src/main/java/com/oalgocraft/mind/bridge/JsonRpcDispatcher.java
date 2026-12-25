package com.oalgocraft.mind.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.google.gson.Strictness;
import com.google.gson.stream.JsonReader;
import com.google.gson.stream.JsonToken;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.RpcHandler;
import java.io.IOException;
import java.io.StringReader;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.LongAdder;

/**
 * Thread-safe JSON-RPC 2.0 dispatcher with per-method timing telemetry.
 *
 * <p>Accepts single or batch JSON-RPC 2.0 requests ({@code {jsonrpc:"2.0", id, method, params}})
 * as well as simplified requests ({@code {method, params}}). Looks up handlers in
 * {@link MindContext#getRpc(String)} and catches all {@link Throwable}s, returning standard
 * JSON-RPC 2.0 error envelopes. Built-in support for {@code rpc.methods} and {@code rpc.stats}
 * ensures introspection works even before {@link CommandRegistry} registers meta handlers.
 */
public final class JsonRpcDispatcher {
    public static final String JSONRPC_VERSION = "2.0";

    public static final int ERR_PARSE = -32700;
    public static final int ERR_INVALID_REQUEST = -32600;
    public static final int ERR_METHOD_NOT_FOUND = -32601;
    public static final int ERR_INVALID_PARAMS = -32602;
    public static final int ERR_INTERNAL = -32000;

    public static final int MAX_BATCH_SIZE = 128;
    private static final int MAX_TRACE_FRAMES = 10;
    private static final int MAX_TRACE_CHARS = 1500;

    private static final Gson GSON = new GsonBuilder()
            .disableHtmlEscaping()
            .serializeNulls()
            .create();

    private final MindContext context;
    private final long startedAtMs = System.currentTimeMillis();

    private final ConcurrentHashMap<String, MethodStats> methodStats = new ConcurrentHashMap<>();
    private final LongAdder totalCalls = new LongAdder();
    private final LongAdder totalErrors = new LongAdder();
    private final LongAdder parseErrors = new LongAdder();
    private final LongAdder invalidRequests = new LongAdder();
    private final LongAdder notFoundErrors = new LongAdder();
    private final LongAdder invalidParamsErrors = new LongAdder();
    private final LongAdder internalErrors = new LongAdder();
    private final LongAdder batchCalls = new LongAdder();

    public JsonRpcDispatcher() {
        this(MindContext.get());
    }

    public JsonRpcDispatcher(MindContext context) {
        this.context = Objects.requireNonNull(context, "context");
        this.context.registerService(JsonRpcDispatcher.class, this);
    }

    /**
     * Parses a raw JSON payload (single or batch) and returns a serialized JSON-RPC 2.0 response.
     * Never throws and never returns {@code null}.
     */
    public String dispatch(String rawJson) {
        return GSON.toJson(dispatchJson(rawJson));
    }

    /**
     * Parses a raw JSON payload (single or batch) and returns a JSON-RPC 2.0 {@link JsonObject}
     * or {@link JsonArray}. Never throws and never returns {@code null}.
     */
    public JsonElement dispatchJson(String rawJson) {
        if (rawJson == null || rawJson.isBlank()) {
            parseErrors.increment();
            totalErrors.increment();
            return errorResponse(JsonNull.INSTANCE, ERR_PARSE, "Parse error: empty request body", null);
        }

        final JsonElement root;
        try {
            root = parseStrict(rawJson);
        } catch (JsonParseException | IOException | IllegalStateException e) {
            parseErrors.increment();
            totalErrors.increment();
            return errorResponse(
                    JsonNull.INSTANCE,
                    ERR_PARSE,
                    "Parse error: " + safeMessage(e),
                    errorData("parse", e)
            );
        }

        if (root.isJsonArray()) {
            return dispatchBatch(root.getAsJsonArray());
        }
        if (root.isJsonObject()) {
            return dispatchObject(root.getAsJsonObject());
        }

        invalidRequests.increment();
        totalErrors.increment();
        return errorResponse(
                JsonNull.INSTANCE,
                ERR_INVALID_REQUEST,
                "Invalid Request: expected JSON object or batch array",
                null
        );
    }

    /**
     * Dispatches a batch array of JSON-RPC 2.0 requests.
     * Empty batches or oversized batches return a single {@code -32600} error object.
     * Strict JSON-RPC 2.0 notifications ({@code jsonrpc:"2.0"} without {@code id}) are executed
     * and omitted from the returned array per spec section 6.
     */
    public JsonArray dispatchBatchRaw(JsonArray batch) {
        JsonElement res = dispatchBatch(batch);
        if (res.isJsonArray()) {
            return res.getAsJsonArray();
        }
        JsonArray wrap = new JsonArray();
        wrap.add(res);
        return wrap;
    }

    private JsonElement dispatchBatch(JsonArray batch) {
        if (batch == null || batch.isEmpty()) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: empty batch",
                    null
            );
        }
        if (batch.size() > MAX_BATCH_SIZE) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: batch size " + batch.size() + " exceeds maximum " + MAX_BATCH_SIZE,
                    null
            );
        }

        batchCalls.increment();
        JsonArray responses = new JsonArray();
        for (JsonElement element : batch) {
            if (!element.isJsonObject()) {
                invalidRequests.increment();
                totalErrors.increment();
                responses.add(errorResponse(
                        JsonNull.INSTANCE,
                        ERR_INVALID_REQUEST,
                        "Invalid Request: batch entry must be a JSON object",
                        null
                ));
                continue;
            }
            JsonObject req = element.getAsJsonObject();
            boolean strictNotification = isStrictNotification(req);
            JsonObject response = dispatchObject(req);
            if (!strictNotification) {
                responses.add(response);
            }
        }
        return responses;
    }

    /**
     * Dispatches a single already-parsed request object and always returns a JSON-RPC 2.0 response
     * envelope (setting {@code id: null} if the request omitted {@code id}).
     */
    public JsonObject dispatchObject(JsonObject request) {
        if (request == null) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(JsonNull.INSTANCE, ERR_INVALID_REQUEST, "Invalid Request: null object", null);
        }

        JsonElement id = extractValidId(request);
        if (id == null) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: 'id' must be a string, number, or null",
                    null
            );
        }

        if (request.has("jsonrpc")) {
            JsonElement ver = request.get("jsonrpc");
            if (!ver.isJsonPrimitive()
                    || !ver.getAsJsonPrimitive().isString()
                    || !JSONRPC_VERSION.equals(ver.getAsString())) {
                invalidRequests.increment();
                totalErrors.increment();
                return errorResponse(
                        id,
                        ERR_INVALID_REQUEST,
                        "Invalid Request: 'jsonrpc' must be \"2.0\"",
                        null
                );
            }
        }

        if (!request.has("method")) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(id, ERR_INVALID_REQUEST, "Invalid Request: missing 'method'", null);
        }

        JsonElement methodEl = request.get("method");
        if (!methodEl.isJsonPrimitive() || !methodEl.getAsJsonPrimitive().isString()) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(id, ERR_INVALID_REQUEST, "Invalid Request: 'method' must be a string", null);
        }

        String method = methodEl.getAsString();
        if (method.isBlank()) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(id, ERR_INVALID_REQUEST, "Invalid Request: 'method' must not be blank", null);
        }

        JsonObject params;
        if (!request.has("params") || request.get("params").isJsonNull()) {
            params = new JsonObject();
        } else if (request.get("params").isJsonObject()) {
            params = request.getAsJsonObject("params").deepCopy();
        } else {
            totalCalls.increment();
            invalidParamsErrors.increment();
            totalErrors.increment();
            recordMethod(method, 0L, true, false, "params must be a JSON object");
            return errorResponse(
                    id,
                    ERR_INVALID_PARAMS,
                    "Invalid params: expected JSON object for method '" + method + "'",
                    null
            );
        }

        return invoke(id, method, params);
    }

    /**
     * Invokes a named RPC method directly and wraps the outcome in a JSON-RPC 2.0 envelope.
     */
    public JsonObject invoke(String method, JsonObject params) {
        return invoke(JsonNull.INSTANCE, method, params != null ? params.deepCopy() : new JsonObject());
    }

    private JsonObject invoke(JsonElement id, String method, JsonObject params) {
        totalCalls.increment();
        Optional<RpcHandler> handlerOpt = resolveHandler(method);
        if (handlerOpt.isEmpty()) {
            notFoundErrors.increment();
            totalErrors.increment();
            recordMethod(method, 0L, true, false, "method not found");
            return errorResponse(id, ERR_METHOD_NOT_FOUND, "Method not found: " + method, null);
        }

        RpcHandler handler = handlerOpt.get();
        long startNs = System.nanoTime();
        try {
            JsonObject result = handler.handle(params);
            long elapsedNs = System.nanoTime() - startNs;
            if (result == null) {
                result = JsonUtil.ok();
            }
            boolean appFailure = isAppFailure(result);
            recordMethod(method, elapsedNs, false, appFailure, appFailure ? extractAppError(result) : null);
            return resultResponse(id, result);
        } catch (InvalidParamsException | IllegalArgumentException e) {
            long elapsedNs = System.nanoTime() - startNs;
            invalidParamsErrors.increment();
            totalErrors.increment();
            String msg = safeMessage(e);
            recordMethod(method, elapsedNs, true, false, msg);
            return errorResponse(id, ERR_INVALID_PARAMS, "Invalid params: " + msg, errorData(method, e));
        } catch (Throwable t) {
            long elapsedNs = System.nanoTime() - startNs;
            internalErrors.increment();
            totalErrors.increment();
            String msg = safeMessage(t);
            recordMethod(method, elapsedNs, true, false, msg);
            return errorResponse(id, ERR_INTERNAL, "Internal error: " + msg, errorData(method, t));
        }
    }

    /**
     * Returns sorted registered RPC method names (including built-ins {@code rpc.methods}
     * and {@code rpc.stats}). If {@code params} contains {@code details=true} or
     * {@code describe=true}, includes catalog descriptions when {@link CommandRegistry} is present.
     */
    public JsonObject methodsJson(JsonObject params) {
        Set<String> names = new TreeSet<>(context.listRpcMethods());
        names.add("rpc.methods");
        names.add("rpc.stats");

        JsonObject out = JsonUtil.ok();
        out.addProperty("count", names.size());
        JsonArray arr = new JsonArray();
        for (String name : names) {
            arr.add(name);
        }
        out.add("methods", arr);

        boolean details = JsonUtil.getBool(params, "details", false)
                || JsonUtil.getBool(params, "describe", false);
        if (details) {
            context.findService(CommandRegistry.class).ifPresent(registry -> {
                JsonArray desc = new JsonArray();
                for (String name : names) {
                    JsonObject entry = new JsonObject();
                    entry.addProperty("name", name);
                    registry.getDescriptor(name).ifPresent(d -> {
                        entry.addProperty("namespace", d.namespace());
                        entry.addProperty("description", d.description());
                        entry.addProperty("schemaHint", d.schemaHint());
                    });
                    desc.add(entry);
                }
                out.add("details", desc);
            });
        }
        return out;
    }

    /**
     * Returns global dispatch counters and per-method timing metrics.
     */
    public JsonObject statsJson() {
        long now = System.currentTimeMillis();
        JsonObject out = JsonUtil.ok();
        out.addProperty("startedAtMs", startedAtMs);
        out.addProperty("uptimeMs", Math.max(0L, now - startedAtMs));

        JsonObject totals = new JsonObject();
        totals.addProperty("calls", totalCalls.sum());
        totals.addProperty("errors", totalErrors.sum());
        totals.addProperty("parseErrors", parseErrors.sum());
        totals.addProperty("invalidRequests", invalidRequests.sum());
        totals.addProperty("notFound", notFoundErrors.sum());
        totals.addProperty("invalidParams", invalidParamsErrors.sum());
        totals.addProperty("internalErrors", internalErrors.sum());
        totals.addProperty("batches", batchCalls.sum());
        out.add("totals", totals);

        JsonObject methods = new JsonObject();
        for (String name : new TreeSet<>(methodStats.keySet())) {
            MethodStats s = methodStats.get(name);
            if (s != null) {
                methods.add(name, s.toJson());
            }
        }
        out.add("methods", methods);
        return out;
    }

    public void resetStats() {
        methodStats.clear();
        totalCalls.reset();
        totalErrors.reset();
        parseErrors.reset();
        invalidRequests.reset();
        notFoundErrors.reset();
        invalidParamsErrors.reset();
        internalErrors.reset();
        batchCalls.reset();
    }

    public long totalCalls() {
        return totalCalls.sum();
    }

    public MindContext context() {
        return context;
    }

    private Optional<RpcHandler> resolveHandler(String method) {
        Optional<RpcHandler> registered = context.getRpc(method);
        if (registered.isPresent()) {
            return registered;
        }
        return switch (method) {
            case "rpc.methods" -> Optional.of(this::methodsJson);
            case "rpc.stats" -> Optional.of(params -> statsJson());
            default -> Optional.empty();
        };
    }

    private void recordMethod(String method, long elapsedNs, boolean rpcError, boolean appFailure, String errorMsg) {
        if (method == null || method.isBlank()) {
            return;
        }
        MethodStats stats = methodStats.computeIfAbsent(method, k -> new MethodStats());
        stats.record(elapsedNs, rpcError, appFailure, errorMsg);
    }

    private static JsonElement parseStrict(String rawJson) throws IOException {
        JsonReader reader = new JsonReader(new StringReader(rawJson));
        reader.setStrictness(Strictness.STRICT);
        JsonElement element = JsonParser.parseReader(reader);
        if (element == null) {
            throw new JsonParseException("Parsed element was null");
        }
        if (reader.peek() != JsonToken.END_DOCUMENT) {
            throw new JsonParseException("Unexpected trailing tokens after JSON document");
        }
        return element;
    }

    private static boolean isStrictNotification(JsonObject req) {
        if (req.has("id") || !req.has("jsonrpc")) {
            return false;
        }
        JsonElement ver = req.get("jsonrpc");
        return ver.isJsonPrimitive()
                && ver.getAsJsonPrimitive().isString()
                && JSONRPC_VERSION.equals(ver.getAsString());
    }

    private static JsonElement extractValidId(JsonObject req) {
        if (!req.has("id") || req.get("id").isJsonNull()) {
            return JsonNull.INSTANCE;
        }
        JsonElement id = req.get("id");
        if (id.isJsonPrimitive()) {
            JsonPrimitive prim = id.getAsJsonPrimitive();
            if (prim.isString() || prim.isNumber()) {
                return id;
            }
        }
        return null;
    }

    private static boolean isAppFailure(JsonObject result) {
        return result.has("ok")
                && result.get("ok").isJsonPrimitive()
                && result.get("ok").getAsJsonPrimitive().isBoolean()
                && !result.get("ok").getAsBoolean();
    }

    private static String extractAppError(JsonObject result) {
        return JsonUtil.getString(result, "error", null);
    }

    public static JsonObject resultResponse(JsonElement id, JsonElement result) {
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", JSONRPC_VERSION);
        resp.add("id", id != null ? id : JsonNull.INSTANCE);
        resp.add("result", result != null ? result : JsonNull.INSTANCE);
        return resp;
    }

    public static JsonObject errorResponse(JsonElement id, int code, String message, JsonObject data) {
        JsonObject err = new JsonObject();
        err.addProperty("code", code);
        err.addProperty("message", message != null ? message : "Unknown error");
        if (data != null) {
            err.add("data", data);
        }
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", JSONRPC_VERSION);
        resp.add("id", id != null ? id : JsonNull.INSTANCE);
        resp.add("error", err);
        return resp;
    }

    private static JsonObject errorData(String method, Throwable t) {
        JsonObject data = new JsonObject();
        data.addProperty("method", method);
        data.addProperty("exception", t.getClass().getName());
        data.addProperty("trace", formatTraceSnippet(t));
        return data;
    }

    static String formatTraceSnippet(Throwable t) {
        StringBuilder sb = new StringBuilder();
        Throwable cur = t;
        int depth = 0;
        while (cur != null && depth < 3 && sb.length() < MAX_TRACE_CHARS) {
            if (depth > 0) {
                sb.append("Caused by: ");
            }
            sb.append(cur.getClass().getName());
            if (cur.getMessage() != null && !cur.getMessage().isBlank()) {
                sb.append(": ").append(cur.getMessage());
            }
            sb.append('\n');
            StackTraceElement[] frames = cur.getStackTrace();
            int limit = Math.min(frames.length, depth == 0 ? MAX_TRACE_FRAMES : 4);
            for (int i = 0; i < limit && sb.length() < MAX_TRACE_CHARS; i++) {
                sb.append("  at ").append(frames[i]).append('\n');
            }
            if (frames.length > limit && sb.length() < MAX_TRACE_CHARS) {
                sb.append("  ... ").append(frames.length - limit).append(" more\n");
            }
            cur = cur.getCause();
            depth++;
        }
        if (sb.length() > MAX_TRACE_CHARS) {
            sb.setLength(MAX_TRACE_CHARS);
        }
        return sb.toString().stripTrailing();
    }

    private static String safeMessage(Throwable t) {
        String msg = t.getMessage();
        return (msg == null || msg.isBlank()) ? t.getClass().getSimpleName() : msg;
    }

    private static double roundMs(double nanos) {
        double ms = nanos / 1_000_000.0;
        return Math.round(ms * 10_000.0) / 10_000.0;
    }

    /**
     * Exception handlers may throw to return JSON-RPC {@code -32602} (Invalid params).
     */
    public static final class InvalidParamsException extends RuntimeException {
        private static final long serialVersionUID = 1L;

        public InvalidParamsException(String message) {
            super(message);
        }

        public InvalidParamsException(String message, Throwable cause) {
            super(message, cause);
        }
    }

    private static final class MethodStats {
        private final LongAdder calls = new LongAdder();
        private final LongAdder errors = new LongAdder();
        private final LongAdder appFailures = new LongAdder();
        private final LongAdder totalNanos = new LongAdder();
        private final AtomicLong minNanos = new AtomicLong(Long.MAX_VALUE);
        private final AtomicLong maxNanos = new AtomicLong(0L);
        private final AtomicLong lastNanos = new AtomicLong(0L);
        private final AtomicLong lastCalledAtMs = new AtomicLong(0L);
        private final AtomicReference<String> lastError = new AtomicReference<>();

        void record(long elapsedNs, boolean rpcError, boolean appFailure, String errorMsg) {
            long clamped = Math.max(0L, elapsedNs);
            calls.increment();
            totalNanos.add(clamped);
            lastNanos.set(clamped);
            minNanos.accumulateAndGet(clamped, Math::min);
            maxNanos.accumulateAndGet(clamped, Math::max);
            lastCalledAtMs.set(System.currentTimeMillis());
            if (rpcError) {
                errors.increment();
                if (errorMsg != null) {
                    lastError.set(errorMsg);
                }
            }
            if (appFailure) {
                appFailures.increment();
                if (errorMsg != null) {
                    lastError.set(errorMsg);
                }
            }
        }

        JsonObject toJson() {
            long c = calls.sum();
            long min = minNanos.get();
            JsonObject o = new JsonObject();
            o.addProperty("calls", c);
            o.addProperty("errors", errors.sum());
            o.addProperty("appFailures", appFailures.sum());
            o.addProperty("avgMs", c == 0 ? 0.0 : roundMs((double) totalNanos.sum() / c));
            o.addProperty("minMs", (c == 0 || min == Long.MAX_VALUE) ? 0.0 : roundMs(min));
            o.addProperty("maxMs", c == 0 ? 0.0 : roundMs(maxNanos.get()));
            o.addProperty("lastMs", c == 0 ? 0.0 : roundMs(lastNanos.get()));
            o.addProperty("lastCalledAtMs", lastCalledAtMs.get());
            String err = lastError.get();
            if (err != null) {
                o.addProperty("lastError", err);
            } else {
                o.add("lastError", JsonNull.INSTANCE);
            }
            return o;
        }
    }
}
