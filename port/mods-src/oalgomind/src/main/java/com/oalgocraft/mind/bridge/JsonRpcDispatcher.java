package com.oalgocraft.mind.bridge;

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
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.RpcHandler;
import java.io.IOException;
import java.io.Reader;
import java.util.Arrays;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.concurrent.atomic.LongAdder;

/**
 * Thread-safe JSON-RPC 2.0 dispatcher with per-method timing telemetry and fast streaming JSON
 * serialization backed by bounded, virtual-thread-safe reusable {@link StringBuilder} buffers.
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

    // Bounded lock-free StringBuilder pool safe for both platform threads and ephemeral virtual threads.
    private static final int SB_POOL_SIZE = 32;
    private static final int SB_POOL_MASK = SB_POOL_SIZE - 1;
    private static final int SB_DEFAULT_CAP = 512;
    private static final int SB_MAX_RETAINED_CAP = 65_536;
    private static final AtomicReferenceArray<StringBuilder> SB_POOL = new AtomicReferenceArray<>(SB_POOL_SIZE);

    static final byte[] EMPTY_BYTES = new byte[0];
    static final byte[] EMPTY_ARRAY_BYTES = new byte[]{'[', ']'};

    private static final String[] ASCII_ESCAPES = new String[128];

    static {
        for (int i = 0; i < 0x20; i++) {
            ASCII_ESCAPES[i] = String.format("\\u%04x", i);
        }
        ASCII_ESCAPES['\b'] = "\\b";
        ASCII_ESCAPES['\t'] = "\\t";
        ASCII_ESCAPES['\n'] = "\\n";
        ASCII_ESCAPES['\f'] = "\\f";
        ASCII_ESCAPES['\r'] = "\\r";
        ASCII_ESCAPES['"'] = "\\\"";
        ASCII_ESCAPES['\\'] = "\\\\";
    }

    private final MindContext context;
    private final long startedAtMs = System.currentTimeMillis();
    private final RpcHandler builtinMethodsHandler = this::methodsJson;
    private final RpcHandler builtinStatsHandler = params -> statsJson();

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
        StringBuilder sb = acquireStringBuilder(256);
        try {
            dispatchStreaming(rawJson, sb);
            return sb.toString();
        } finally {
            releaseStringBuilder(sb);
        }
    }

    /**
     * Fast path for HTTP transport: parses, dispatches, and streams directly to UTF-8 bytes
     * without allocating an intermediate response {@link String} or outer envelope {@link JsonObject}.
     */
    byte[] dispatchToUtf8Bytes(String rawJson) {
        StringBuilder sb = acquireStringBuilder(256);
        try {
            dispatchStreaming(rawJson, sb);
            if (sb.length() == 2 && sb.charAt(0) == '[' && sb.charAt(1) == ']') {
                return EMPTY_ARRAY_BYTES;
            }
            return encodeUtf8(sb);
        } finally {
            releaseStringBuilder(sb);
        }
    }

    private void dispatchStreaming(String rawJson, StringBuilder out) {
        if (rawJson == null || rawJson.isBlank()) {
            parseErrors.increment();
            totalErrors.increment();
            appendErrorEnvelope(out, JsonNull.INSTANCE, ERR_PARSE, "Parse error: empty request body", null);
            return;
        }

        final JsonElement root;
        try {
            root = parseStrict(rawJson);
        } catch (JsonParseException | IOException | IllegalStateException e) {
            parseErrors.increment();
            totalErrors.increment();
            appendErrorEnvelope(
                    out,
                    JsonNull.INSTANCE,
                    ERR_PARSE,
                    "Parse error: " + safeMessage(e),
                    errorData("parse", e)
            );
            return;
        }

        if (root.isJsonArray()) {
            dispatchBatchStreaming(root.getAsJsonArray(), out);
            return;
        }
        if (root.isJsonObject()) {
            dispatchObjectStreaming(root.getAsJsonObject(), false, out);
            return;
        }

        invalidRequests.increment();
        totalErrors.increment();
        appendErrorEnvelope(
                out,
                JsonNull.INSTANCE,
                ERR_INVALID_REQUEST,
                "Invalid Request: expected JSON object or batch array",
                null
        );
    }

    private void dispatchBatchStreaming(JsonArray batch, StringBuilder out) {
        if (batch == null || batch.isEmpty()) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(
                    out,
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: empty batch",
                    null
            );
            return;
        }
        int sz = batch.size();
        if (sz > MAX_BATCH_SIZE) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(
                    out,
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: batch size " + sz + " exceeds maximum " + MAX_BATCH_SIZE,
                    null
            );
            return;
        }

        batchCalls.increment();
        out.append('[');
        boolean first = true;
        for (int i = 0; i < sz; i++) {
            JsonElement element = batch.get(i);
            if (!element.isJsonObject()) {
                invalidRequests.increment();
                totalErrors.increment();
                if (!first) {
                    out.append(',');
                }
                first = false;
                appendErrorEnvelope(
                        out,
                        JsonNull.INSTANCE,
                        ERR_INVALID_REQUEST,
                        "Invalid Request: batch entry must be a JSON object",
                        null
                );
                continue;
            }
            JsonObject req = element.getAsJsonObject();
            boolean strictNotification = isStrictNotification(req);
            if (strictNotification) {
                // Execute notification for side effects & metrics without writing to response array.
                dispatchObjectInternal(req, false);
            } else {
                if (!first) {
                    out.append(',');
                }
                first = false;
                dispatchObjectStreaming(req, false, out);
            }
        }
        out.append(']');
    }

    private void dispatchObjectStreaming(JsonObject request, boolean copyParams, StringBuilder out) {
        if (request == null) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(out, JsonNull.INSTANCE, ERR_INVALID_REQUEST, "Invalid Request: null object", null);
            return;
        }

        JsonElement id = extractValidId(request);
        if (id == null) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(
                    out,
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: 'id' must be a string, number, or null",
                    null
            );
            return;
        }

        JsonElement ver = request.get("jsonrpc");
        if (ver != null) {
            if (!ver.isJsonPrimitive()
                    || !ver.getAsJsonPrimitive().isString()
                    || !JSONRPC_VERSION.equals(ver.getAsString())) {
                invalidRequests.increment();
                totalErrors.increment();
                appendErrorEnvelope(
                        out,
                        id,
                        ERR_INVALID_REQUEST,
                        "Invalid Request: 'jsonrpc' must be \"2.0\"",
                        null
                );
                return;
            }
        }

        JsonElement methodEl = request.get("method");
        if (methodEl == null) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(out, id, ERR_INVALID_REQUEST, "Invalid Request: missing 'method'", null);
            return;
        }
        if (!methodEl.isJsonPrimitive() || !methodEl.getAsJsonPrimitive().isString()) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(out, id, ERR_INVALID_REQUEST, "Invalid Request: 'method' must be a string", null);
            return;
        }

        String method = methodEl.getAsString();
        if (method.isBlank()) {
            invalidRequests.increment();
            totalErrors.increment();
            appendErrorEnvelope(out, id, ERR_INVALID_REQUEST, "Invalid Request: 'method' must not be blank", null);
            return;
        }

        JsonElement paramsEl = request.get("params");
        JsonObject params;
        if (paramsEl == null || paramsEl.isJsonNull()) {
            params = new JsonObject();
        } else if (paramsEl.isJsonObject()) {
            JsonObject rawObj = paramsEl.getAsJsonObject();
            params = copyParams ? rawObj.deepCopy() : rawObj;
        } else {
            totalCalls.increment();
            invalidParamsErrors.increment();
            totalErrors.increment();
            recordMethod(method, 0L, true, false, "params must be a JSON object");
            appendErrorEnvelope(
                    out,
                    id,
                    ERR_INVALID_PARAMS,
                    "Invalid params: expected JSON object for method '" + method + "'",
                    null
            );
            return;
        }

        invokeStreaming(id, method, params, out);
    }

    private void invokeStreaming(JsonElement id, String method, JsonObject params, StringBuilder out) {
        totalCalls.increment();
        RpcHandler handler = resolveHandlerDirect(method);
        if (handler == null) {
            notFoundErrors.increment();
            totalErrors.increment();
            recordMethod(method, 0L, true, false, "method not found");
            appendErrorEnvelope(out, id, ERR_METHOD_NOT_FOUND, "Method not found: " + method, null);
            return;
        }

        long startNs = System.nanoTime();
        try {
            JsonObject result = handler.handle(params);
            long elapsedNs = System.nanoTime() - startNs;
            if (result == null) {
                recordMethod(method, elapsedNs, false, false, null);
                appendOkResultEnvelope(out, id);
                return;
            }
            boolean appFailure = isAppFailure(result);
            recordMethod(method, elapsedNs, false, appFailure, appFailure ? extractAppError(result) : null);
            appendResultEnvelope(out, id, result);
        } catch (InvalidParamsException | IllegalArgumentException e) {
            long elapsedNs = System.nanoTime() - startNs;
            invalidParamsErrors.increment();
            totalErrors.increment();
            String msg = safeMessage(e);
            recordMethod(method, elapsedNs, true, false, msg);
            appendErrorEnvelope(out, id, ERR_INVALID_PARAMS, "Invalid params: " + msg, errorData(method, e));
        } catch (Throwable t) {
            long elapsedNs = System.nanoTime() - startNs;
            internalErrors.increment();
            totalErrors.increment();
            String msg = safeMessage(t);
            recordMethod(method, elapsedNs, true, false, msg);
            appendErrorEnvelope(out, id, ERR_INTERNAL, "Internal error: " + msg, errorData(method, t));
        }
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
            return dispatchBatch(root.getAsJsonArray(), false);
        }
        if (root.isJsonObject()) {
            return dispatchObjectInternal(root.getAsJsonObject(), false);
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
        JsonElement res = dispatchBatch(batch, true);
        if (res.isJsonArray()) {
            return res.getAsJsonArray();
        }
        JsonArray wrap = new JsonArray(1);
        wrap.add(res);
        return wrap;
    }

    private JsonElement dispatchBatch(JsonArray batch, boolean copyParams) {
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
        int sz = batch.size();
        if (sz > MAX_BATCH_SIZE) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(
                    JsonNull.INSTANCE,
                    ERR_INVALID_REQUEST,
                    "Invalid Request: batch size " + sz + " exceeds maximum " + MAX_BATCH_SIZE,
                    null
            );
        }

        batchCalls.increment();
        JsonArray responses = new JsonArray(sz);
        for (int i = 0; i < sz; i++) {
            JsonElement element = batch.get(i);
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
            JsonObject response = dispatchObjectInternal(req, copyParams);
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
        return dispatchObjectInternal(request, true);
    }

    private JsonObject dispatchObjectInternal(JsonObject request, boolean copyParams) {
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

        JsonElement ver = request.get("jsonrpc");
        if (ver != null) {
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

        JsonElement methodEl = request.get("method");
        if (methodEl == null) {
            invalidRequests.increment();
            totalErrors.increment();
            return errorResponse(id, ERR_INVALID_REQUEST, "Invalid Request: missing 'method'", null);
        }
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

        JsonElement paramsEl = request.get("params");
        JsonObject params;
        if (paramsEl == null || paramsEl.isJsonNull()) {
            params = new JsonObject();
        } else if (paramsEl.isJsonObject()) {
            JsonObject rawObj = paramsEl.getAsJsonObject();
            params = copyParams ? rawObj.deepCopy() : rawObj;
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
        RpcHandler handler = resolveHandlerDirect(method);
        if (handler == null) {
            notFoundErrors.increment();
            totalErrors.increment();
            recordMethod(method, 0L, true, false, "method not found");
            return errorResponse(id, ERR_METHOD_NOT_FOUND, "Method not found: " + method, null);
        }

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
        JsonArray arr = new JsonArray(names.size());
        for (String name : names) {
            arr.add(name);
        }
        out.add("methods", arr);

        boolean details = JsonUtil.getBool(params, "details", false)
                || JsonUtil.getBool(params, "describe", false);
        if (details) {
            context.findService(CommandRegistry.class).ifPresent(registry -> {
                JsonArray desc = new JsonArray(names.size());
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

    private RpcHandler resolveHandlerDirect(String method) {
        Optional<RpcHandler> registered = context.getRpc(method);
        if (registered.isPresent()) {
            return registered.get();
        }
        if ("rpc.methods".equals(method)) {
            return builtinMethodsHandler;
        }
        if ("rpc.stats".equals(method)) {
            return builtinStatsHandler;
        }
        return null;
    }

    private void recordMethod(String method, long elapsedNs, boolean rpcError, boolean appFailure, String errorMsg) {
        if (method == null || method.isBlank()) {
            return;
        }
        MethodStats stats = methodStats.get(method);
        if (stats == null) {
            stats = methodStats.computeIfAbsent(method, k -> new MethodStats());
        }
        stats.record(elapsedNs, rpcError, appFailure, errorMsg);
    }

    private static JsonElement parseStrict(String rawJson) throws IOException {
        JsonReader reader = new JsonReader(new UnsynchronizedStringReader(rawJson));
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
        if (req.get("id") != null) {
            return false;
        }
        JsonElement ver = req.get("jsonrpc");
        return ver != null
                && ver.isJsonPrimitive()
                && ver.getAsJsonPrimitive().isString()
                && JSONRPC_VERSION.equals(ver.getAsString());
    }

    private static JsonElement extractValidId(JsonObject req) {
        JsonElement id = req.get("id");
        if (id == null || id.isJsonNull()) {
            return JsonNull.INSTANCE;
        }
        if (id.isJsonPrimitive()) {
            JsonPrimitive prim = id.getAsJsonPrimitive();
            if (prim.isString() || prim.isNumber()) {
                return id;
            }
        }
        return null;
    }

    private static boolean isAppFailure(JsonObject result) {
        JsonElement ok = result.get("ok");
        return ok != null
                && ok.isJsonPrimitive()
                && ok.getAsJsonPrimitive().isBoolean()
                && !ok.getAsBoolean();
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
        StringBuilder sb = new StringBuilder(512);
        Throwable cur = t;
        int depth = 0;
        while (cur != null && depth < 3 && sb.length() < MAX_TRACE_CHARS) {
            if (depth > 0) {
                sb.append("Caused by: ");
            }
            sb.append(cur.getClass().getName());
            String msg = cur.getMessage();
            if (msg != null && !msg.isBlank()) {
                sb.append(": ").append(msg);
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
        int end = sb.length();
        while (end > 0 && Character.isWhitespace(sb.charAt(end - 1))) {
            end--;
        }
        return end == sb.length() ? sb.toString() : sb.substring(0, end);
    }

    private static String safeMessage(Throwable t) {
        String msg = t.getMessage();
        return (msg == null || msg.isBlank()) ? t.getClass().getSimpleName() : msg;
    }

    private static double roundMs(double nanos) {
        double ms = nanos / 1_000_000.0;
        return Math.round(ms * 10_000.0) / 10_000.0;
    }

    // -------------------------------------------------------------------------
    // Shared Fast Streaming JSON Serializer & Pooled Buffer Helpers (package-private)
    // -------------------------------------------------------------------------

    static StringBuilder acquireStringBuilder(int minCapacity) {
        int idx = (int) (Thread.currentThread().threadId() & SB_POOL_MASK);
        StringBuilder sb = SB_POOL.getAndSet(idx, null);
        if (sb == null) {
            sb = SB_POOL.getAndSet((idx + 1) & SB_POOL_MASK, null);
        }
        if (sb == null) {
            return new StringBuilder(Math.max(SB_DEFAULT_CAP, minCapacity));
        }
        sb.setLength(0);
        if (minCapacity > sb.capacity()) {
            sb.ensureCapacity(minCapacity);
        }
        return sb;
    }

    static void releaseStringBuilder(StringBuilder sb) {
        if (sb == null || sb.capacity() > SB_MAX_RETAINED_CAP) {
            return;
        }
        sb.setLength(0);
        int idx = (int) (Thread.currentThread().threadId() & SB_POOL_MASK);
        if (!SB_POOL.compareAndSet(idx, null, sb)) {
            SB_POOL.compareAndSet((idx + 1) & SB_POOL_MASK, null, sb);
        }
    }

    static String toJsonString(JsonElement element, boolean serializeNulls) {
        StringBuilder sb = acquireStringBuilder(256);
        try {
            appendJsonElement(sb, element, serializeNulls);
            return sb.toString();
        } finally {
            releaseStringBuilder(sb);
        }
    }

    static byte[] toUtf8Bytes(JsonElement element, boolean serializeNulls) {
        StringBuilder sb = acquireStringBuilder(256);
        try {
            appendJsonElement(sb, element, serializeNulls);
            return encodeUtf8(sb);
        } finally {
            releaseStringBuilder(sb);
        }
    }

    static byte[] toUtf8BytesWithNewline(JsonElement element, boolean serializeNulls) {
        StringBuilder sb = acquireStringBuilder(256);
        try {
            appendJsonElement(sb, element, serializeNulls);
            sb.append('\n');
            return encodeUtf8(sb);
        } finally {
            releaseStringBuilder(sb);
        }
    }

    static byte[] formatErrorJsonUtf8(String code, String message) {
        StringBuilder sb = acquireStringBuilder(128);
        try {
            sb.append("{\"ok\":false,\"error\":");
            appendJsonString(sb, message != null ? message : "unknown error");
            sb.append(",\"code\":");
            appendJsonString(sb, code != null ? code : "ERROR");
            sb.append('}');
            return encodeUtf8(sb);
        } finally {
            releaseStringBuilder(sb);
        }
    }

    static byte[] formatJsonRpcErrorUtf8(JsonElement id, int code, String message) {
        StringBuilder sb = acquireStringBuilder(128);
        try {
            appendErrorEnvelope(sb, id, code, message != null ? message : "error", null);
            return encodeUtf8(sb);
        } finally {
            releaseStringBuilder(sb);
        }
    }

    /**
     * Streams a {@link MindEvent} JSON object directly without allocating an intermediate
     * {@link JsonObject} or calling {@link JsonObject#deepCopy()} on {@link MindEvent#data()}.
     */
    static void appendMindEventJson(
            StringBuilder sb,
            MindEvent event,
            boolean includeEventType,
            boolean serializeNulls
    ) {
        sb.append("{\"seq\":");
        sb.append(event.seq());
        sb.append(",\"ts\":");
        sb.append(event.timestampMs());
        sb.append(",\"topic\":");
        appendJsonString(sb, event.topic() != null ? event.topic() : "general");
        sb.append(",\"severity\":");
        appendJsonString(sb, event.severity() != null ? event.severity() : "INFO");
        sb.append(",\"data\":");
        JsonObject data = event.data();
        if (data == null) {
            sb.append("{}");
        } else {
            appendJsonObject(sb, data, serializeNulls);
        }
        if (includeEventType) {
            sb.append(",\"type\":\"event\"");
        }
        sb.append('}');
    }

    private static void appendOkResultEnvelope(StringBuilder sb, JsonElement id) {
        sb.append("{\"jsonrpc\":\"2.0\",\"id\":");
        appendJsonElement(sb, id != null ? id : JsonNull.INSTANCE, true);
        sb.append(",\"result\":{\"ok\":true}}");
    }

    private static void appendResultEnvelope(StringBuilder sb, JsonElement id, JsonElement result) {
        sb.append("{\"jsonrpc\":\"2.0\",\"id\":");
        appendJsonElement(sb, id != null ? id : JsonNull.INSTANCE, true);
        sb.append(",\"result\":");
        appendJsonElement(sb, result != null ? result : JsonNull.INSTANCE, true);
        sb.append('}');
    }

    private static void appendErrorEnvelope(
            StringBuilder sb,
            JsonElement id,
            int code,
            String message,
            JsonObject data
    ) {
        sb.append("{\"jsonrpc\":\"2.0\",\"id\":");
        appendJsonElement(sb, id != null ? id : JsonNull.INSTANCE, true);
        sb.append(",\"error\":{\"code\":");
        sb.append(code);
        sb.append(",\"message\":");
        appendJsonString(sb, message != null ? message : "Unknown error");
        if (data != null) {
            sb.append(",\"data\":");
            appendJsonObject(sb, data, true);
        }
        sb.append("}}");
    }

    static void appendJsonElement(StringBuilder sb, JsonElement element, boolean serializeNulls) {
        if (element == null || element.isJsonNull()) {
            sb.append("null");
            return;
        }
        if (element.isJsonPrimitive()) {
            appendJsonPrimitive(sb, element.getAsJsonPrimitive());
            return;
        }
        if (element.isJsonObject()) {
            appendJsonObject(sb, element.getAsJsonObject(), serializeNulls);
            return;
        }
        if (element.isJsonArray()) {
            appendJsonArray(sb, element.getAsJsonArray(), serializeNulls);
            return;
        }
        sb.append("null");
    }

    private static void appendJsonObject(StringBuilder sb, JsonObject obj, boolean serializeNulls) {
        sb.append('{');
        boolean first = true;
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            JsonElement val = entry.getValue();
            if (!serializeNulls && (val == null || val.isJsonNull())) {
                continue;
            }
            if (!first) {
                sb.append(',');
            } else {
                first = false;
            }
            appendJsonString(sb, entry.getKey());
            sb.append(':');
            appendJsonElement(sb, val, serializeNulls);
        }
        sb.append('}');
    }

    private static void appendJsonArray(StringBuilder sb, JsonArray arr, boolean serializeNulls) {
        sb.append('[');
        int sz = arr.size();
        for (int i = 0; i < sz; i++) {
            if (i > 0) {
                sb.append(',');
            }
            appendJsonElement(sb, arr.get(i), serializeNulls);
        }
        sb.append(']');
    }

    private static void appendJsonPrimitive(StringBuilder sb, JsonPrimitive prim) {
        if (prim.isBoolean()) {
            sb.append(prim.getAsBoolean() ? "true" : "false");
            return;
        }
        if (prim.isString()) {
            appendJsonString(sb, prim.getAsString());
            return;
        }
        if (prim.isNumber()) {
            Number n = prim.getAsNumber();
            if (n instanceof Integer || n instanceof Long || n instanceof Short || n instanceof Byte) {
                sb.append(n.longValue());
            } else if (n instanceof Double d) {
                double v = d.doubleValue();
                if (!Double.isFinite(v)) {
                    throw new IllegalArgumentException("Numeric values must be finite, but was " + v);
                }
                sb.append(v);
            } else if (n instanceof Float f) {
                float v = f.floatValue();
                if (!Float.isFinite(v)) {
                    throw new IllegalArgumentException("Numeric values must be finite, but was " + v);
                }
                sb.append(v);
            } else {
                String s = n.toString();
                if ("NaN".equals(s) || "Infinity".equals(s) || "-Infinity".equals(s)) {
                    throw new IllegalArgumentException("Numeric values must be finite, but was " + s);
                }
                sb.append(s);
            }
            return;
        }
        sb.append("null");
    }

    static void appendJsonString(StringBuilder sb, String s) {
        if (s == null) {
            sb.append("null");
            return;
        }
        sb.append('"');
        int len = s.length();
        int last = 0;
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            String esc;
            if (c < 0x80) {
                esc = ASCII_ESCAPES[c];
            } else if (c == '\u2028') {
                esc = "\\u2028";
            } else if (c == '\u2029') {
                esc = "\\u2029";
            } else {
                esc = null;
            }
            if (esc != null) {
                if (last < i) {
                    sb.append(s, last, i);
                }
                sb.append(esc);
                last = i + 1;
            }
        }
        if (last < len) {
            sb.append(s, last, len);
        }
        sb.append('"');
    }

    /**
     * Single-pass UTF-8 encoder with a zero-intermediate-String ASCII fast path.
     * Matches {@link String#getBytes(java.nio.charset.Charset)} with {@code StandardCharsets.UTF_8}
     * bit-for-bit including 2/3/4-byte code points and unpaired surrogate replacement ({@code '?'}).
     */
    static byte[] encodeUtf8(StringBuilder sb) {
        int len = sb.length();
        if (len == 0) {
            return EMPTY_BYTES;
        }
        byte[] out = new byte[len];
        for (int i = 0; i < len; i++) {
            char c = sb.charAt(i);
            if (c < 0x80) {
                out[i] = (byte) c;
            } else {
                return encodeUtf8Slow(sb, out, i, len);
            }
        }
        return out;
    }

    private static byte[] encodeUtf8Slow(StringBuilder sb, byte[] asciiPrefix, int startIdx, int len) {
        int maxBytes = startIdx + (len - startIdx) * 3;
        byte[] out = new byte[maxBytes];
        if (startIdx > 0) {
            System.arraycopy(asciiPrefix, 0, out, 0, startIdx);
        }
        int pos = startIdx;
        for (int i = startIdx; i < len; i++) {
            char c = sb.charAt(i);
            if (c < 0x80) {
                out[pos++] = (byte) c;
            } else if (c < 0x800) {
                out[pos++] = (byte) (0xC0 | (c >> 6));
                out[pos++] = (byte) (0x80 | (c & 0x3F));
            } else if (Character.isHighSurrogate(c)) {
                if (i + 1 < len) {
                    char low = sb.charAt(i + 1);
                    if (Character.isLowSurrogate(low)) {
                        int cp = Character.toCodePoint(c, low);
                        out[pos++] = (byte) (0xF0 | (cp >> 18));
                        out[pos++] = (byte) (0x80 | ((cp >> 12) & 0x3F));
                        out[pos++] = (byte) (0x80 | ((cp >> 6) & 0x3F));
                        out[pos++] = (byte) (0x80 | (cp & 0x3F));
                        i++;
                        continue;
                    }
                }
                out[pos++] = (byte) '?';
            } else if (Character.isLowSurrogate(c)) {
                out[pos++] = (byte) '?';
            } else {
                out[pos++] = (byte) (0xE0 | (c >> 12));
                out[pos++] = (byte) (0x80 | ((c >> 6) & 0x3F));
                out[pos++] = (byte) (0x80 | (c & 0x3F));
            }
        }
        return pos == out.length ? out : Arrays.copyOf(out, pos);
    }

    /**
     * Unsynchronized {@link Reader} over a {@link String} avoiding {@link java.io.StringReader}'s
     * per-read monitor acquisition during strict JSON parsing.
     */
    private static final class UnsynchronizedStringReader extends Reader {
        private final String src;
        private final int length;
        private int pos;

        UnsynchronizedStringReader(String src) {
            this.src = src;
            this.length = src.length();
        }

        @Override
        public int read(char[] cbuf, int off, int len) {
            if (len == 0) {
                return 0;
            }
            if (pos >= length) {
                return -1;
            }
            int n = Math.min(length - pos, len);
            src.getChars(pos, pos + n, cbuf, off);
            pos += n;
            return n;
        }

        @Override
        public void close() {
            pos = length;
        }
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
            lastNanos.lazySet(clamped);
            long curMin = minNanos.get();
            while (clamped < curMin && !minNanos.compareAndSet(curMin, clamped)) {
                curMin = minNanos.get();
            }
            long curMax = maxNanos.get();
            while (clamped > curMax && !maxNanos.compareAndSet(curMax, clamped)) {
                curMax = maxNanos.get();
            }
            lastCalledAtMs.lazySet(System.currentTimeMillis());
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
