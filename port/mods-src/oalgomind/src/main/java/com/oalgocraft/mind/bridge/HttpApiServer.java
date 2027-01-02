package com.oalgocraft.mind.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonSyntaxException;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.RpcHandler;
import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.LongAdder;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Loopback-only HTTP/1.1 API server for OalgoMind built on JDK 25 {@link HttpServer}.
 *
 * <p>Security model:
 * <ul>
 *   <li>Binds strictly to {@code 127.0.0.1} (never wildcard addresses).</li>
 *   <li>Validates {@code Host} header against loopback names to defeat DNS rebinding.</li>
 *   <li>Restricts CORS strictly to {@code http://127.0.0.1(:port)} and {@code http://localhost(:port)}.</li>
 *   <li>Enforces constant-time Bearer token authentication on every endpoint except
 *       {@code /health} (no secrets) and static {@code /console} web assets.</li>
 * </ul>
 *
 * <p>Zero compile-time dependencies on optional sibling subsystems: {@code JsonRpcDispatcher}
 * and {@code SseStreamHandler} are discovered dynamically via {@link MindContext}.
 */
public final class HttpApiServer implements AutoCloseable {
    public static final int DEFAULT_PORT = 28765;
    public static final String DEFAULT_MOD_ID = "oalgomind";
    public static final String DEFAULT_MOD_VERSION = "1.0.0-mc26.4";
    public static final String TOKEN_HEADER = "X-OalgoMind-Token";

    private static final String LOOPBACK_HOST = "127.0.0.1";
    private static final String WEB_RESOURCE_ROOT = "/assets/oalgomind/web/";
    private static final String JSON_RPC_DISPATCHER_CLASS = "com.oalgocraft.mind.bridge.JsonRpcDispatcher";
    private static final String SSE_STREAM_HANDLER_CLASS = "com.oalgocraft.mind.bridge.SseStreamHandler";
    private static final Class<?> JSON_RPC_DISPATCHER_TYPE = tryResolveOptionalClass(JSON_RPC_DISPATCHER_CLASS);
    private static final Class<?> SSE_STREAM_HANDLER_TYPE = tryResolveOptionalClass(SSE_STREAM_HANDLER_CLASS);
    private static final int BACKLOG = 64;
    private static final int MAX_REQUEST_BODY_BYTES = 4 * 1024 * 1024;
    private static final int STOP_DELAY_SECONDS = 1;
    private static final long PID = ProcessHandle.current().pid();
    private static final String CONTENT_TYPE_JSON = "application/json; charset=utf-8";

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.http");
    private static final Gson GSON_FALLBACK = new GsonBuilder()
            .disableHtmlEscaping()
            .serializeNulls()
            .create();

    private static final Map<String, String> STATIC_CONTENT_TYPES = Map.ofEntries(
            Map.entry(".html", "text/html; charset=utf-8"),
            Map.entry(".css", "text/css; charset=utf-8"),
            Map.entry(".js", "application/javascript; charset=utf-8"),
            Map.entry(".mjs", "application/javascript; charset=utf-8"),
            Map.entry(".json", CONTENT_TYPE_JSON),
            Map.entry(".svg", "image/svg+xml"),
            Map.entry(".png", "image/png"),
            Map.entry(".jpg", "image/jpeg"),
            Map.entry(".jpeg", "image/jpeg"),
            Map.entry(".ico", "image/x-icon"),
            Map.entry(".woff2", "font/woff2")
    );

    private static final Map<String, byte[]> STATIC_ASSET_CACHE = new ConcurrentHashMap<>();
    private static final Map<String, String> STATIC_ASSET_ETAGS = new ConcurrentHashMap<>();
    private static final Map<Class<?>, Optional<Method>> DISPATCHER_STRING_METHOD_CACHE = new ConcurrentHashMap<>();
    private static final byte[] ASSET_MISSING = new byte[0];

    private final int configuredPort;
    private final byte[] expectedTokenBytes;
    private final String modId;
    private final String modVersion;
    private final String healthPrefix;
    private final String healthMid;
    private final long startedAtMs;
    private final LongAdder rpcCount = new LongAdder();

    private volatile HttpServer server;
    private volatile ExecutorService executor;
    private volatile int boundPort;

    public HttpApiServer(int port, String bearerToken) {
        this(port, bearerToken, DEFAULT_MOD_VERSION);
    }

    public HttpApiServer(int port, String bearerToken, String modVersion) {
        this(port, bearerToken, DEFAULT_MOD_ID, modVersion);
    }

    public HttpApiServer(int port, String bearerToken, String modId, String modVersion) {
        if (port < 0 || port > 65535) {
            throw new IllegalArgumentException("Invalid HTTP port: " + port);
        }
        this.configuredPort = port;
        this.expectedTokenBytes = (bearerToken != null && !bearerToken.isBlank())
                ? bearerToken.trim().getBytes(StandardCharsets.UTF_8)
                : new byte[0];
        this.modId = (modId != null && !modId.isBlank()) ? modId : DEFAULT_MOD_ID;
        this.modVersion = (modVersion != null && !modVersion.isBlank()) ? modVersion : DEFAULT_MOD_VERSION;
        this.startedAtMs = System.currentTimeMillis();
        this.boundPort = port;

        StringBuilder pre = new StringBuilder(96);
        pre.append("{\"ok\":true,\"mod\":");
        JsonRpcDispatcher.appendJsonString(pre, this.modId);
        pre.append(",\"version\":");
        JsonRpcDispatcher.appendJsonString(pre, this.modVersion);
        pre.append(",\"uptimeMs\":");
        this.healthPrefix = pre.toString();
        this.healthMid = ",\"pid\":" + PID + ",\"rpcCount\":";
    }

    public synchronized void start() throws IOException {
        if (this.server != null) {
            return;
        }
        InetAddress loopback = InetAddress.getByName(LOOPBACK_HOST);
        HttpServer http = HttpServer.create(new InetSocketAddress(loopback, configuredPort), BACKLOG);
        ExecutorService exec = Executors.newThreadPerTaskExecutor(
                Thread.ofVirtual().name("oalgomind-http-", 0).factory()
        );
        http.setExecutor(exec);
        http.createContext("/", this::handleSafely);
        try {
            http.start();
        } catch (Throwable t) {
            exec.shutdownNow();
            throw t;
        }
        this.executor = exec;
        this.server = http;
        this.boundPort = http.getAddress().getPort();
        LOG.info("[oalgomind] HTTP API server listening on http://{}:{}", LOOPBACK_HOST, this.boundPort);
    }

    public synchronized void stop() {
        HttpServer http = this.server;
        ExecutorService exec = this.executor;
        this.server = null;
        this.executor = null;
        if (http != null) {
            try {
                http.stop(STOP_DELAY_SECONDS);
            } catch (Throwable ignored) {
            }
        }
        if (exec != null) {
            exec.shutdownNow();
            try {
                exec.awaitTermination(2, TimeUnit.SECONDS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
        if (http != null) {
            LOG.info("[oalgomind] HTTP API server stopped (port {})", this.boundPort);
        }
    }

    @Override
    public void close() {
        stop();
    }

    public int port() {
        return boundPort;
    }

    public boolean isRunning() {
        return server != null;
    }

    public long rpcCount() {
        return rpcCount.sum();
    }

    public long uptimeMs() {
        return Math.max(0L, System.currentTimeMillis() - startedAtMs);
    }

    private void handleSafely(HttpExchange exchange) {
        boolean delegatedToSse = false;
        try {
            delegatedToSse = dispatch(exchange);
        } catch (Throwable t) {
            if (!isClientDisconnect(t)) {
                LOG.warn("[oalgomind] Unhandled HTTP error for {}: {}",
                        safeRequestPath(exchange), t.toString());
                if (!delegatedToSse) {
                    sendJsonError(exchange, 500, "INTERNAL_ERROR",
                            t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                }
            }
        } finally {
            if (!delegatedToSse) {
                try {
                    exchange.close();
                } catch (Throwable ignored) {
                }
            }
        }
    }

    private boolean dispatch(HttpExchange exchange) throws IOException {
        Headers respHeaders = exchange.getResponseHeaders();
        respHeaders.set("X-Content-Type-Options", "nosniff");
        respHeaders.set("Referrer-Policy", "no-referrer");

        Headers reqHeaders = exchange.getRequestHeaders();
        String host = reqHeaders.getFirst("Host");
        if (host != null && !host.isBlank() && !isLoopbackHostHeader(host)) {
            sendJsonError(exchange, 403, "FORBIDDEN_HOST", "Host header must be loopback");
            return false;
        }

        String origin = reqHeaders.getFirst("Origin");
        boolean originAllowed = false;
        if (origin != null && !origin.isBlank()) {
            originAllowed = applyCorsHeadersIfLoopback(origin, respHeaders);
        }

        String method = exchange.getRequestMethod();
        if ("OPTIONS".equalsIgnoreCase(method)) {
            if (origin != null && !origin.isBlank() && !originAllowed) {
                sendJsonError(exchange, 403, "FORBIDDEN_ORIGIN", "Origin not allowed");
                return false;
            }
            sendEmpty(exchange, 204);
            return false;
        }

        URI uri = exchange.getRequestURI();
        String rawPath = uri.getRawPath();
        if (rawPath == null || rawPath.isEmpty() || containsTraversal(rawPath)) {
            sendJsonError(exchange, 400, "BAD_PATH", "Invalid request path");
            return false;
        }

        if ("/health".equals(rawPath)) {
            handleHealth(exchange, method);
            return false;
        }

        if ("/console".equals(rawPath) || rawPath.startsWith("/console/")
                || "/console.css".equals(rawPath) || "/console.js".equals(rawPath)) {
            handleConsoleStatic(exchange, method, rawPath);
            return false;
        }

        Map<String, String> query = parseQueryParams(uri.getRawQuery());

        if (!isAuthorized(reqHeaders, query)) {
            respHeaders.set("WWW-Authenticate", "Bearer realm=\"oalgomind\"");
            sendJsonError(exchange, 401, "UNAUTHORIZED", "Missing or invalid bearer token");
            return false;
        }

        respHeaders.set("Cache-Control", "no-store");

        switch (rawPath) {
            case "/rpc" -> {
                if (!requireMethod(exchange, method, "POST")) {
                    return false;
                }
                handleRpc(exchange);
            }
            case "/rpc/methods" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                handleRpcMethods(exchange);
            }
            case "/state" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                handleRpcGet(exchange, "state.snapshot", queryParamsToJson(query));
            }
            case "/frame.png" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                handleFrame(exchange, query, "png", "image/png");
            }
            case "/frame.jpg", "/frame.jpeg" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                handleFrame(exchange, query, "jpeg", "image/jpeg");
            }
            case "/ui" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putBool(params, query, "includeTooltips");
                putBool(params, query, "includeHidden");
                handleRpcGet(exchange, "ui.inspect", params);
            }
            case "/spatial" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putInt(params, query, "rx");
                putInt(params, query, "ry");
                putInt(params, query, "rz");
                putInt(params, query, "cx");
                putInt(params, query, "cy");
                putInt(params, query, "cz");
                putInt(params, query, "radius");
                putBool(params, query, "compact");
                handleRpcGet(exchange, "spatial.scan", params);
            }
            case "/audio" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putLong(params, query, "since");
                putInt(params, query, "limit");
                putDouble(params, query, "minVolume");
                handleRpcGet(exchange, "audio.recent", params);
            }
            case "/chat" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putLong(params, query, "since");
                putInt(params, query, "limit");
                handleRpcGet(exchange, "chat.recent", params);
            }
            case "/logs" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putLong(params, query, "since");
                putInt(params, query, "limit");
                putString(params, query, "level");
                putString(params, query, "search");
                putString(params, query, "logger");
                handleRpcGet(exchange, "logs.recent", params);
            }
            case "/events" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                return handleEvents(exchange);
            }
            case "/knowledge/search" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putString(params, query, "q");
                putString(params, query, "type");
                putInt(params, query, "limit");
                handleRpcGet(exchange, "knowledge.search", params);
            }
            case "/knowledge/recipe" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putString(params, query, "item");
                handleRpcGet(exchange, "knowledge.recipes", params);
            }
            case "/knowledge/playbook" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putString(params, query, "topic");
                handleRpcGet(exchange, "knowledge.playbook", params);
            }
            case "/tasks" -> {
                if (!requireMethod(exchange, method, "GET")) {
                    return false;
                }
                JsonObject params = queryParamsToJson(query);
                putBool(params, query, "includeDone");
                handleRpcGet(exchange, "task.list", params);
            }
            case "/tasks/cancel" -> {
                if (!requireMethod(exchange, method, "POST")) {
                    return false;
                }
                handleTaskCancel(exchange, query);
            }
            default -> sendJsonError(exchange, 404, "NOT_FOUND", "Not found: " + rawPath);
        }
        return false;
    }

    private void handleHealth(HttpExchange exchange, String method) {
        if (!"GET".equalsIgnoreCase(method) && !"HEAD".equalsIgnoreCase(method)) {
            exchange.getResponseHeaders().set("Allow", "GET, HEAD, OPTIONS");
            sendJsonError(exchange, 405, "METHOD_NOT_ALLOWED", "Method not allowed");
            return;
        }
        exchange.getResponseHeaders().set("Cache-Control", "no-store");
        if ("HEAD".equalsIgnoreCase(method)) {
            exchange.getResponseHeaders().set("Content-Type", CONTENT_TYPE_JSON);
            sendEmpty(exchange, 200);
            return;
        }
        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(160);
        byte[] bytes;
        try {
            sb.append(healthPrefix)
                    .append(uptimeMs())
                    .append(healthMid)
                    .append(rpcCount.sum())
                    .append('}');
            bytes = JsonRpcDispatcher.encodeUtf8(sb);
        } finally {
            JsonRpcDispatcher.releaseStringBuilder(sb);
        }
        sendBytes(exchange, 200, CONTENT_TYPE_JSON, bytes);
    }

    private void handleConsoleStatic(HttpExchange exchange, String method, String rawPath) {
        if (!"GET".equalsIgnoreCase(method) && !"HEAD".equalsIgnoreCase(method)) {
            exchange.getResponseHeaders().set("Allow", "GET, HEAD, OPTIONS");
            sendJsonError(exchange, 405, "METHOD_NOT_ALLOWED", "Method not allowed");
            return;
        }

        String assetName;
        if ("/console".equals(rawPath) || "/console/".equals(rawPath)) {
            assetName = "index.html";
        } else if (rawPath.startsWith("/console/")) {
            assetName = rawPath.substring("/console/".length());
        } else {
            assetName = rawPath.substring(1);
        }

        if (assetName.isEmpty() || !isSafeAssetPath(assetName) || assetName.contains("..")) {
            sendJsonError(exchange, 404, "NOT_FOUND", "Console asset not found");
            return;
        }

        String contentType = contentTypeForAsset(assetName);
        if (contentType == null) {
            sendJsonError(exchange, 404, "NOT_FOUND", "Console asset type not allowed");
            return;
        }

        String resourcePath = WEB_RESOURCE_ROOT + assetName;
        byte[] bytes = STATIC_ASSET_CACHE.computeIfAbsent(resourcePath, rp -> {
            try (InputStream in = HttpApiServer.class.getResourceAsStream(rp)) {
                if (in == null) {
                    return ASSET_MISSING;
                }
                return in.readAllBytes();
            } catch (IOException e) {
                return null;
            }
        });
        if (bytes == null) {
            sendJsonError(exchange, 500, "INTERNAL_ERROR", "Failed reading console asset");
            return;
        }
        if (bytes == ASSET_MISSING) {
            sendJsonError(exchange, 404, "NOT_FOUND", "Console asset missing: " + assetName);
            return;
        }

        String etag = STATIC_ASSET_ETAGS.computeIfAbsent(resourcePath, rp -> {
            java.util.zip.CRC32 crc = new java.util.zip.CRC32();
            crc.update(bytes);
            return "W/\"" + bytes.length + "-" + Long.toHexString(crc.getValue()) + "\"";
        });
        Headers headers = exchange.getResponseHeaders();
        headers.set("Content-Type", contentType);
        headers.set("Cache-Control", "no-cache");
        headers.set("ETag", etag);
        String ifNoneMatch = exchange.getRequestHeaders().getFirst("If-None-Match");
        if (etag.equals(ifNoneMatch)) {
            sendEmpty(exchange, 304);
            return;
        }
        if ("HEAD".equalsIgnoreCase(method)) {
            sendEmpty(exchange, 200);
            return;
        }
        sendBytes(exchange, 200, contentType, bytes);
    }

    private void handleRpc(HttpExchange exchange) {
        byte[] bodyBytes = readBodyBounded(exchange);
        if (bodyBytes == null) {
            return;
        }
        String rawBody = new String(bodyBytes, StandardCharsets.UTF_8).trim();
        if (rawBody.isEmpty()) {
            sendBytes(exchange, 200, CONTENT_TYPE_JSON,
                    JsonRpcDispatcher.formatJsonRpcErrorUtf8(JsonNull.INSTANCE, -32600, "Invalid Request: empty body"));
            return;
        }

        Optional<Object> dispatcherOpt = findOptionalService(JSON_RPC_DISPATCHER_TYPE);
        if (dispatcherOpt.isPresent()) {
            Object dispatcher = dispatcherOpt.get();
            if (dispatcher instanceof JsonRpcDispatcher direct) {
                rpcCount.increment();
                byte[] outBytes = direct.dispatchToUtf8Bytes(rawBody);
                if (outBytes == null || outBytes.length == 0
                        || (outBytes.length == 2 && outBytes[0] == '[' && outBytes[1] == ']')) {
                    sendEmpty(exchange, 204);
                } else {
                    sendBytes(exchange, 200, CONTENT_TYPE_JSON, outBytes);
                }
                return;
            }
            Optional<String> dispatched = tryInvokeDispatcher(dispatcher, rawBody);
            if (dispatched.isPresent()) {
                rpcCount.increment();
                String out = dispatched.get();
                if (out == null || out.isBlank() || "[]".equals(out.trim())) {
                    sendEmpty(exchange, 204);
                } else {
                    sendBytes(exchange, 200, CONTENT_TYPE_JSON, out.getBytes(StandardCharsets.UTF_8));
                }
                return;
            }
        }

        JsonElement parsed;
        try {
            parsed = JsonParser.parseString(rawBody);
        } catch (JsonSyntaxException e) {
            sendBytes(exchange, 200, CONTENT_TYPE_JSON,
                    JsonRpcDispatcher.formatJsonRpcErrorUtf8(JsonNull.INSTANCE, -32700, "Parse error: " + e.getMessage()));
            return;
        }

        if (parsed.isJsonArray()) {
            JsonArray batch = parsed.getAsJsonArray();
            if (batch.isEmpty()) {
                sendBytes(exchange, 200, CONTENT_TYPE_JSON,
                        JsonRpcDispatcher.formatJsonRpcErrorUtf8(JsonNull.INSTANCE, -32600, "Invalid Request: empty batch"));
                return;
            }
            JsonArray responses = new JsonArray(batch.size());
            for (int i = 0; i < batch.size(); i++) {
                RpcOutcome outcome = executeRpcElement(batch.get(i));
                if (!outcome.isNotification()) {
                    responses.add(outcome.payload());
                }
            }
            if (responses.isEmpty()) {
                sendEmpty(exchange, 204);
            } else {
                sendJson(exchange, 200, responses);
            }
            return;
        }

        RpcOutcome outcome = executeRpcElement(parsed);
        if (outcome.isNotification()) {
            sendEmpty(exchange, 204);
            return;
        }
        sendJson(exchange, outcome.httpStatus(), outcome.payload());
    }

    private RpcOutcome executeRpcElement(JsonElement elem) {
        if (elem == null || !elem.isJsonObject()) {
            return new RpcOutcome(200, jsonRpcError(JsonNull.INSTANCE, -32600, "Invalid Request"), false);
        }
        JsonObject req = elem.getAsJsonObject();
        boolean isJsonRpc = req.get("jsonrpc") != null;
        JsonElement rawId = req.get("id");
        boolean hasId = rawId != null;
        JsonElement id = hasId ? rawId : JsonNull.INSTANCE;

        JsonElement methodEl = req.get("method");
        if (methodEl == null || !methodEl.isJsonPrimitive()
                || !methodEl.getAsJsonPrimitive().isString()) {
            if (isJsonRpc) {
                return new RpcOutcome(200, jsonRpcError(id, -32600, "Invalid Request: missing method"), false);
            }
            return new RpcOutcome(400, JsonUtil.err("INVALID_REQUEST", "Missing string field 'method'"), false);
        }

        String method = methodEl.getAsString().trim();
        if (method.isEmpty()) {
            if (isJsonRpc) {
                return new RpcOutcome(200, jsonRpcError(id, -32600, "Invalid Request: blank method"), false);
            }
            return new RpcOutcome(400, JsonUtil.err("INVALID_REQUEST", "Blank field 'method'"), false);
        }

        JsonObject params = new JsonObject();
        JsonElement paramsEl = req.get("params");
        if (paramsEl != null && !paramsEl.isJsonNull()) {
            if (!paramsEl.isJsonObject()) {
                if (isJsonRpc) {
                    return new RpcOutcome(200, jsonRpcError(id, -32602, "Invalid params: expected JSON object"), false);
                }
                return new RpcOutcome(400, JsonUtil.err("INVALID_PARAMS", "Field 'params' must be a JSON object"), false);
            }
            params = paramsEl.getAsJsonObject();
        }

        boolean isNotification = isJsonRpc && !hasId;
        Optional<RpcHandler> handlerOpt = MindContext.get().getRpc(method);
        if (handlerOpt.isEmpty()) {
            if (isNotification) {
                return new RpcOutcome(204, JsonNull.INSTANCE, true);
            }
            if (isJsonRpc) {
                return new RpcOutcome(200, jsonRpcError(id, -32601, "Method not found: " + method), false);
            }
            return new RpcOutcome(404, JsonUtil.err("METHOD_NOT_FOUND", "Method not found: " + method), false);
        }

        rpcCount.increment();
        try {
            JsonObject result = handlerOpt.get().handle(params);
            if (isNotification) {
                return new RpcOutcome(204, JsonNull.INSTANCE, true);
            }
            JsonObject safeResult = result != null ? result : JsonUtil.ok();
            if (isJsonRpc) {
                JsonObject resp = new JsonObject();
                resp.addProperty("jsonrpc", "2.0");
                resp.add("id", id);
                resp.add("result", safeResult);
                return new RpcOutcome(200, resp, false);
            }
            return new RpcOutcome(200, safeResult, false);
        } catch (Throwable t) {
            if (isNotification) {
                return new RpcOutcome(204, JsonNull.INSTANCE, true);
            }
            String message = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
            if (isJsonRpc) {
                return new RpcOutcome(200, jsonRpcError(id, -32000, message), false);
            }
            return new RpcOutcome(500, JsonUtil.err("INTERNAL_ERROR", message), false);
        }
    }

    private void handleRpcMethods(HttpExchange exchange) {
        Optional<RpcHandler> handlerOpt = MindContext.get().getRpc("rpc.methods");
        if (handlerOpt.isPresent()) {
            rpcCount.increment();
            try {
                JsonObject res = handlerOpt.get().handle(new JsonObject());
                if (res != null && JsonUtil.getBool(res, "ok", false) && res.get("methods") != null) {
                    sendJson(exchange, 200, res);
                    return;
                }
            } catch (Throwable ignored) {
                // Fall back to direct MindContext listing.
            }
        }
        Set<String> methods = MindContext.get().listRpcMethods();
        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(64 + methods.size() * 24);
        byte[] bytes;
        try {
            sb.append("{\"ok\":true,\"count\":").append(methods.size()).append(",\"methods\":[");
            boolean first = true;
            for (String m : methods) {
                if (!first) {
                    sb.append(',');
                } else {
                    first = false;
                }
                JsonRpcDispatcher.appendJsonString(sb, m);
            }
            sb.append("]}");
            bytes = JsonRpcDispatcher.encodeUtf8(sb);
        } finally {
            JsonRpcDispatcher.releaseStringBuilder(sb);
        }
        sendBytes(exchange, 200, CONTENT_TYPE_JSON, bytes);
    }

    private void handleFrame(HttpExchange exchange, Map<String, String> query,
                             String defaultFormat, String defaultContentType) {
        Optional<RpcHandler> handlerOpt = MindContext.get().getRpc("vision.capture");
        if (handlerOpt.isEmpty()) {
            sendJsonError(exchange, 404, "METHOD_NOT_FOUND", "Method not found: vision.capture");
            return;
        }

        JsonObject params = queryParamsToJson(query);
        params.addProperty("format", defaultFormat);
        params.addProperty("includeBase64", true);
        putInt(params, query, "width");
        putInt(params, query, "height");
        if (params.get("width") != null && params.get("maxWidth") == null) {
            params.add("maxWidth", params.get("width"));
        }
        if (params.get("height") != null && params.get("maxHeight") == null) {
            params.add("maxHeight", params.get("height"));
        }
        putInt(params, query, "maxWidth");
        putInt(params, query, "maxHeight");
        putDouble(params, query, "quality");
        putInt(params, query, "downscale");

        rpcCount.increment();
        JsonObject result;
        try {
            result = handlerOpt.get().handle(params);
        } catch (Throwable t) {
            String msg = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
            sendJsonError(exchange, 500, "INTERNAL_ERROR", msg);
            return;
        }

        if (result == null || !JsonUtil.getBool(result, "ok", true)) {
            sendJson(exchange, 503, result != null ? result : JsonUtil.err("CAPTURE_FAILED", "Empty vision result"));
            return;
        }

        String base64 = firstNonBlank(
                JsonUtil.getString(result, "base64", null),
                JsonUtil.getString(result, "data", null),
                JsonUtil.getString(result, "image", null),
                JsonUtil.getString(result, "imageBase64", null),
                JsonUtil.getString(result, "bytesBase64", null)
        );
        if (base64 == null) {
            sendJsonError(exchange, 502, "CAPTURE_NO_DATA", "vision.capture returned no image bytes");
            return;
        }

        int commaIdx = base64.indexOf(',');
        if (base64.startsWith("data:") && commaIdx > 0) {
            base64 = base64.substring(commaIdx + 1);
        }

        byte[] imageBytes;
        try {
            imageBytes = Base64.getMimeDecoder().decode(base64);
        } catch (IllegalArgumentException e) {
            sendJsonError(exchange, 502, "CAPTURE_BAD_BASE64", "vision.capture returned invalid base64");
            return;
        }

        String contentType = firstNonBlank(
                JsonUtil.getString(result, "contentType", null),
                JsonUtil.getString(result, "mimeType", null),
                defaultContentType
        );
        Headers headers = exchange.getResponseHeaders();
        int width = JsonUtil.getInt(result, "width", -1);
        int height = JsonUtil.getInt(result, "height", -1);
        if (width > 0) {
            headers.set("X-OalgoMind-Width", Integer.toString(width));
        }
        if (height > 0) {
            headers.set("X-OalgoMind-Height", Integer.toString(height));
        }
        sendBytes(exchange, 200, contentType, imageBytes);
    }

    private boolean handleEvents(HttpExchange exchange) throws IOException {
        Optional<Object> sseOpt = findOptionalService(SSE_STREAM_HANDLER_TYPE);
        if (sseOpt.isEmpty()) {
            sseOpt = MindContext.get().findService(HttpHandler.class).map(h -> h);
        }
        if (sseOpt.isEmpty() || !(sseOpt.get() instanceof HttpHandler handler)) {
            sendJsonError(exchange, 503, "SERVICE_UNAVAILABLE", "SSE stream handler not registered");
            return false;
        }
        handler.handle(exchange);
        return true;
    }

    private void handleTaskCancel(HttpExchange exchange, Map<String, String> query) {
        byte[] bodyBytes = readBodyBounded(exchange);
        if (bodyBytes == null) {
            return;
        }
        JsonObject params = new JsonObject();
        String rawBody = new String(bodyBytes, StandardCharsets.UTF_8).trim();
        if (!rawBody.isEmpty()) {
            try {
                JsonElement el = JsonParser.parseString(rawBody);
                if (!el.isJsonObject()) {
                    sendJsonError(exchange, 400, "INVALID_JSON", "Expected JSON object body");
                    return;
                }
                params = el.getAsJsonObject();
            } catch (JsonSyntaxException e) {
                sendJsonError(exchange, 400, "INVALID_JSON", "Malformed JSON body: " + e.getMessage());
                return;
            }
        }
        if (params.get("id") == null && params.get("taskId") != null) {
            params.add("id", params.get("taskId"));
        }
        if (params.get("id") == null) {
            String qId = query.get("id");
            if (qId != null) {
                params.addProperty("id", qId);
            }
        }
        boolean cancelAll = JsonUtil.getBool(params, "all", false)
                || "true".equalsIgnoreCase(query.get("all"));
        String method = cancelAll ? "task.cancel_all" : "task.cancel";
        handleRpcGet(exchange, method, params);
    }

    private void handleRpcGet(HttpExchange exchange, String method, JsonObject params) {
        Optional<RpcHandler> handlerOpt = MindContext.get().getRpc(method);
        if (handlerOpt.isEmpty()) {
            sendJsonError(exchange, 404, "METHOD_NOT_FOUND", "Method not found: " + method);
            return;
        }
        rpcCount.increment();
        try {
            JsonObject result = handlerOpt.get().handle(params != null ? params : new JsonObject());
            sendJson(exchange, 200, result != null ? result : JsonUtil.ok());
        } catch (Throwable t) {
            String msg = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
            sendJsonError(exchange, 500, "INTERNAL_ERROR", msg);
        }
    }

    private boolean isAuthorized(Headers headers, Map<String, String> query) {
        if (expectedTokenBytes.length == 0) {
            return false;
        }
        String authHeader = headers.getFirst("Authorization");
        if (authHeader != null) {
            String trimmed = authHeader.trim();
            if (trimmed.length() > 7 && trimmed.regionMatches(true, 0, "Bearer ", 0, 7)) {
                String candidate = trimmed.substring(7).trim();
                if (tokenMatches(candidate)) {
                    return true;
                }
            }
        }
        String customHeader = headers.getFirst(TOKEN_HEADER);
        if (customHeader != null && tokenMatches(customHeader.trim())) {
            return true;
        }
        String queryToken = query.get("token");
        return queryToken != null && tokenMatches(queryToken.trim());
    }

    private boolean tokenMatches(String candidate) {
        if (candidate == null || candidate.isEmpty() || expectedTokenBytes.length == 0) {
            return false;
        }
        return MessageDigest.isEqual(
                expectedTokenBytes,
                candidate.getBytes(StandardCharsets.UTF_8)
        );
    }

    private static boolean applyCorsHeadersIfLoopback(String originHeader, Headers respHeaders) {
        try {
            String trimmed = originHeader.trim();
            URI origin = URI.create(trimmed);
            String scheme = origin.getScheme();
            String host = origin.getHost();
            if (scheme == null || host == null) {
                return false;
            }
            if (!"http".equalsIgnoreCase(scheme)) {
                return false;
            }
            if (!"127.0.0.1".equalsIgnoreCase(host) && !"localhost".equalsIgnoreCase(host)) {
                return false;
            }
            int port = origin.getPort();
            if (port != -1 && (port < 1 || port > 65535)) {
                return false;
            }
            if (origin.getRawUserInfo() != null
                    || (origin.getRawPath() != null && !origin.getRawPath().isEmpty())
                    || origin.getRawQuery() != null
                    || origin.getRawFragment() != null) {
                return false;
            }
            respHeaders.set("Access-Control-Allow-Origin", trimmed);
            respHeaders.add("Vary", "Origin");
            respHeaders.set("Access-Control-Allow-Headers",
                    "Authorization, Content-Type, X-OalgoMind-Token, Last-Event-ID");
            respHeaders.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
            respHeaders.set("Access-Control-Max-Age", "600");
            return true;
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    private static boolean requireMethod(HttpExchange exchange, String actual, String expected) {
        if (expected.equalsIgnoreCase(actual)) {
            return true;
        }
        exchange.getResponseHeaders().set("Allow", expected + ", OPTIONS");
        sendJsonError(exchange, 405, "METHOD_NOT_ALLOWED", "Expected " + expected);
        return false;
    }

    private byte[] readBodyBounded(HttpExchange exchange) {
        String clHeader = exchange.getRequestHeaders().getFirst("Content-Length");
        int readCap = MAX_REQUEST_BODY_BYTES + 1;
        if (clHeader != null && !clHeader.isEmpty()) {
            try {
                long declared = Long.parseLong(clHeader.trim());
                if (declared > MAX_REQUEST_BODY_BYTES) {
                    sendJsonError(exchange, 413, "PAYLOAD_TOO_LARGE",
                            "Request body exceeds " + MAX_REQUEST_BODY_BYTES + " bytes");
                    return null;
                }
                if (declared >= 0L) {
                    readCap = (int) declared + 1;
                }
            } catch (NumberFormatException ignored) {
            }
        }
        try (InputStream in = exchange.getRequestBody()) {
            byte[] data = in.readNBytes(readCap);
            if (data.length > MAX_REQUEST_BODY_BYTES) {
                sendJsonError(exchange, 413, "PAYLOAD_TOO_LARGE",
                        "Request body exceeds " + MAX_REQUEST_BODY_BYTES + " bytes");
                return null;
            }
            return data;
        } catch (IOException e) {
            if (!isClientDisconnect(e)) {
                sendJsonError(exchange, 400, "READ_ERROR", "Failed reading request body");
            }
            return null;
        }
    }

    private static Class<?> tryResolveOptionalClass(String fqcn) {
        try {
            return Class.forName(fqcn, false, HttpApiServer.class.getClassLoader());
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Optional<Object> findOptionalService(Class<?> cls) {
        if (cls == null) {
            return Optional.empty();
        }
        try {
            return MindContext.get().findService(cls).map(o -> o);
        } catch (Throwable ignored) {
            return Optional.empty();
        }
    }

    private static Optional<String> tryInvokeDispatcher(Object dispatcher, String rawBody) {
        if (dispatcher instanceof JsonRpcDispatcher direct) {
            return Optional.of(direct.dispatch(rawBody));
        }
        Class<?> cls = dispatcher.getClass();
        String[] names = {"dispatch", "handle", "dispatchRaw", "handleRaw", "dispatchJson", "execute"};
        Optional<Method> cachedStrMethod = DISPATCHER_STRING_METHOD_CACHE.computeIfAbsent(cls, c -> {
            for (String name : names) {
                try {
                    return Optional.of(c.getMethod(name, String.class));
                } catch (NoSuchMethodException ignored) {
                }
            }
            return Optional.empty();
        });
        if (cachedStrMethod.isPresent()) {
            try {
                Object result = cachedStrMethod.get().invoke(dispatcher, rawBody);
                return Optional.of(stringifyDispatchResult(result));
            } catch (InvocationTargetException ite) {
                Throwable cause = ite.getCause() != null ? ite.getCause() : ite;
                String msg = cause.getMessage() != null ? cause.getMessage() : cause.getClass().getSimpleName();
                return Optional.of(JsonRpcDispatcher.toJsonString(jsonRpcError(JsonNull.INSTANCE, -32000, msg), true));
            } catch (Throwable ignored) {
                return Optional.empty();
            }
        }
        JsonElement parsed;
        try {
            parsed = JsonParser.parseString(rawBody);
        } catch (JsonSyntaxException e) {
            return Optional.of(JsonRpcDispatcher.toJsonString(
                    jsonRpcError(JsonNull.INSTANCE, -32700, "Parse error: " + e.getMessage()), true));
        }
        List<Class<?>> argTypes = new ArrayList<>(2);
        argTypes.add(JsonElement.class);
        if (parsed.isJsonObject()) {
            argTypes.add(JsonObject.class);
        }
        for (Class<?> argType : argTypes) {
            for (String name : names) {
                try {
                    Method m = cls.getMethod(name, argType);
                    Object arg = argType == JsonObject.class ? parsed.getAsJsonObject() : parsed;
                    Object result = m.invoke(dispatcher, arg);
                    return Optional.of(stringifyDispatchResult(result));
                } catch (NoSuchMethodException ignored) {
                } catch (InvocationTargetException ite) {
                    Throwable cause = ite.getCause() != null ? ite.getCause() : ite;
                    String msg = cause.getMessage() != null ? cause.getMessage() : cause.getClass().getSimpleName();
                    return Optional.of(JsonRpcDispatcher.toJsonString(
                            jsonRpcError(JsonNull.INSTANCE, -32000, msg), true));
                } catch (Throwable ignored) {
                    return Optional.empty();
                }
            }
        }
        return Optional.empty();
    }

    private static String stringifyDispatchResult(Object result) {
        if (result == null) {
            return "";
        }
        if (result instanceof Optional<?> opt) {
            return opt.map(HttpApiServer::stringifyDispatchResult).orElse("");
        }
        if (result instanceof String s) {
            return s;
        }
        if (result instanceof JsonElement el) {
            return JsonRpcDispatcher.toJsonString(el, true);
        }
        return GSON_FALLBACK.toJson(result);
    }

    /**
     * Zero-allocation validator matching {@code ^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$}
     * (case-insensitive) after trimming surrounding whitespace.
     */
    static boolean isLoopbackHostHeader(String rawHost) {
        if (rawHost == null) {
            return false;
        }
        int start = 0;
        int end = rawHost.length();
        while (start < end && rawHost.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && rawHost.charAt(end - 1) <= ' ') {
            end--;
        }
        int len = end - start;
        if (len < 5) {
            return false;
        }
        int portStart;
        if (len >= 9 && rawHost.regionMatches(true, start, "127.0.0.1", 0, 9)) {
            portStart = start + 9;
        } else if (len >= 9 && rawHost.regionMatches(true, start, "localhost", 0, 9)) {
            portStart = start + 9;
        } else if (rawHost.regionMatches(false, start, "[::1]", 0, 5)) {
            portStart = start + 5;
        } else {
            return false;
        }
        if (portStart == end) {
            return true;
        }
        if (rawHost.charAt(portStart) != ':') {
            return false;
        }
        int digits = end - (portStart + 1);
        if (digits < 1 || digits > 5) {
            return false;
        }
        for (int i = portStart + 1; i < end; i++) {
            char c = rawHost.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    /**
     * Zero-allocation validator matching {@code ^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*$}.
     */
    private static boolean isSafeAssetPath(String path) {
        int len = path.length();
        if (len == 0) {
            return false;
        }
        int segLen = 0;
        for (int i = 0; i < len; i++) {
            char c = path.charAt(i);
            if (c == '/') {
                if (segLen == 0) {
                    return false;
                }
                segLen = 0;
            } else if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
                    || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-') {
                segLen++;
            } else {
                return false;
            }
        }
        return segLen > 0;
    }

    /**
     * Single-pass zero-allocation traversal check matching {@code ..}, {@code \}, {@code \0},
     * {@code %2e}, {@code %2f}, {@code %5c}, {@code %00} (case-insensitive).
     */
    static boolean containsTraversal(String rawPath) {
        int len = rawPath.length();
        for (int i = 0; i < len; i++) {
            char c = rawPath.charAt(i);
            if (c == '\\' || c == '\0') {
                return true;
            }
            if (c == '.' && i + 1 < len && rawPath.charAt(i + 1) == '.') {
                return true;
            }
            if (c == '%' && i + 2 < len) {
                char h1 = rawPath.charAt(i + 1);
                char h2 = rawPath.charAt(i + 2);
                if (h1 == '2' && (h2 == 'e' || h2 == 'E' || h2 == 'f' || h2 == 'F')) {
                    return true;
                }
                if (h1 == '5' && (h2 == 'c' || h2 == 'C')) {
                    return true;
                }
                if (h1 == '0' && h2 == '0') {
                    return true;
                }
            }
        }
        return false;
    }

    private static String contentTypeForAsset(String assetName) {
        int dot = assetName.lastIndexOf('.');
        if (dot < 0 || dot == assetName.length() - 1) {
            return null;
        }
        String ext = assetName.substring(dot).toLowerCase(Locale.ROOT);
        return STATIC_CONTENT_TYPES.get(ext);
    }

    private static Map<String, String> parseQueryParams(String rawQuery) {
        if (rawQuery == null || rawQuery.isEmpty()) {
            return Collections.emptyMap();
        }
        Map<String, String> out = new LinkedHashMap<>();
        int len = rawQuery.length();
        int pos = 0;
        while (pos < len) {
            int amp = rawQuery.indexOf('&', pos);
            int end = amp < 0 ? len : amp;
            if (end > pos) {
                int eq = rawQuery.indexOf('=', pos);
                boolean hasEq = eq >= pos && eq < end;
                String rawKey = rawQuery.substring(pos, hasEq ? eq : end);
                String rawVal = hasEq ? rawQuery.substring(eq + 1, end) : "";
                try {
                    String key = decodeComponent(rawKey);
                    String val = decodeComponent(rawVal);
                    if (!key.isEmpty()) {
                        out.put(key, val);
                    }
                } catch (IllegalArgumentException ignored) {
                    // Ignore malformed percent-encoding instead of crashing request handling.
                }
            }
            if (amp < 0) {
                break;
            }
            pos = amp + 1;
        }
        return out;
    }

    private static String decodeComponent(String raw) {
        if (raw.indexOf('%') < 0 && raw.indexOf('+') < 0) {
            return raw;
        }
        return URLDecoder.decode(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject queryParamsToJson(Map<String, String> query) {
        JsonObject params = new JsonObject();
        if (query.isEmpty()) {
            return params;
        }
        for (Map.Entry<String, String> entry : query.entrySet()) {
            if (!"token".equals(entry.getKey())) {
                params.addProperty(entry.getKey(), entry.getValue());
            }
        }
        return params;
    }

    private static void putString(JsonObject target, Map<String, String> query, String key) {
        if (query.isEmpty()) {
            return;
        }
        String val = query.get(key);
        if (val != null) {
            target.addProperty(key, val);
        }
    }

    private static void putInt(JsonObject target, Map<String, String> query, String key) {
        if (query.isEmpty()) {
            return;
        }
        String val = query.get(key);
        if (val == null || val.isBlank()) {
            return;
        }
        try {
            target.addProperty(key, Integer.parseInt(val.trim()));
        } catch (NumberFormatException ignored) {
        }
    }

    private static void putLong(JsonObject target, Map<String, String> query, String key) {
        if (query.isEmpty()) {
            return;
        }
        String val = query.get(key);
        if (val == null || val.isBlank()) {
            return;
        }
        try {
            target.addProperty(key, Long.parseLong(val.trim()));
        } catch (NumberFormatException ignored) {
        }
    }

    private static void putDouble(JsonObject target, Map<String, String> query, String key) {
        if (query.isEmpty()) {
            return;
        }
        String val = query.get(key);
        if (val == null || val.isBlank()) {
            return;
        }
        try {
            double d = Double.parseDouble(val.trim());
            if (Double.isFinite(d)) {
                target.addProperty(key, d);
            }
        } catch (NumberFormatException ignored) {
        }
    }

    private static void putBool(JsonObject target, Map<String, String> query, String key) {
        if (query.isEmpty()) {
            return;
        }
        String val = query.get(key);
        if (val == null || val.isBlank()) {
            return;
        }
        String trimmed = val.trim();
        if ("true".equalsIgnoreCase(trimmed) || "1".equals(trimmed)) {
            target.addProperty(key, true);
        } else if ("false".equalsIgnoreCase(trimmed) || "0".equals(trimmed)) {
            target.addProperty(key, false);
        }
    }

    private static JsonObject jsonRpcError(JsonElement id, int code, String message) {
        JsonObject err = new JsonObject();
        err.addProperty("code", code);
        err.addProperty("message", message != null ? message : "error");
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", "2.0");
        resp.add("id", id != null ? id : JsonNull.INSTANCE);
        resp.add("error", err);
        return resp;
    }

    private static void sendJson(HttpExchange exchange, int status, JsonElement body) {
        byte[] bytes = JsonRpcDispatcher.toUtf8Bytes(body, true);
        sendBytes(exchange, status, CONTENT_TYPE_JSON, bytes);
    }

    private static void sendJsonError(HttpExchange exchange, int status, String code, String message) {
        byte[] bytes = JsonRpcDispatcher.formatErrorJsonUtf8(code, message);
        sendBytes(exchange, status, CONTENT_TYPE_JSON, bytes);
    }

    private static void sendEmpty(HttpExchange exchange, int status) {
        try {
            exchange.sendResponseHeaders(status, -1);
        } catch (IOException ignored) {
        }
    }

    private static void sendBytes(HttpExchange exchange, int status, String contentType, byte[] bytes) {
        try {
            exchange.getResponseHeaders().set("Content-Type", contentType);
            if (bytes == null || bytes.length == 0) {
                exchange.sendResponseHeaders(status, -1);
                return;
            }
            exchange.sendResponseHeaders(status, bytes.length);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        } catch (IOException ignored) {
            // Client disconnected before response finished.
        }
    }

    private static boolean isClientDisconnect(Throwable t) {
        String msg = t.getMessage();
        if (msg == null || msg.isEmpty()) {
            return false;
        }
        return containsIgnoreCase(msg, "broken pipe")
                || containsIgnoreCase(msg, "connection reset")
                || containsIgnoreCase(msg, "stream is closed")
                || containsIgnoreCase(msg, "connection aborted");
    }

    private static boolean containsIgnoreCase(String haystack, String needle) {
        int nLen = needle.length();
        int max = haystack.length() - nLen;
        for (int i = 0; i <= max; i++) {
            if (haystack.regionMatches(true, i, needle, 0, nLen)) {
                return true;
            }
        }
        return false;
    }

    private static String safeRequestPath(HttpExchange exchange) {
        try {
            return exchange.getRequestURI().getRawPath();
        } catch (Throwable ignored) {
            return "<unknown>";
        }
    }

    private static String firstNonBlank(String... candidates) {
        for (String c : candidates) {
            if (c != null && !c.isBlank()) {
                return c;
            }
        }
        return null;
    }

    private record RpcOutcome(int httpStatus, JsonElement payload, boolean isNotification) {
    }
}
