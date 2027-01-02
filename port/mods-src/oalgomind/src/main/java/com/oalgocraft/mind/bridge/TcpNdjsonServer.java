package com.oalgocraft.mind.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonSyntaxException;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.RpcHandler;
import java.io.BufferedOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketException;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.LongAdder;
import java.util.concurrent.locks.LockSupport;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Loopback-only ({@code 127.0.0.1}) newline-delimited JSON (NDJSON) TCP control &amp;
 * live-event streaming server.
 *
 * <p>Requires Bearer token authentication via {@code "token": "<bearer>"} on the first
 * message or every message. Supports both OalgoCraft control socket envelopes
 * ({@code {"token":..., "cmd":"<method>", "args":{...}}}) and JSON-RPC 2.0 envelopes
 * ({@code {"jsonrpc":"2.0", "id":..., "method":"...", "params":{...}}}), plus
 * {@code "cmd":"subscribe"} for multiplexed live NDJSON event push and
 * {@code "cmd":"unsubscribe"} to stop streaming.
 */
public final class TcpNdjsonServer implements AutoCloseable {
    public static final int DEFAULT_PORT = 28766;
    public static final int DEFAULT_EVENT_QUEUE_CAPACITY = 1024;
    private static final int MAX_LINE_BYTES = 4 * 1024 * 1024;
    private static final int PRE_AUTH_TIMEOUT_MS = 30_000;
    private static final int WRITER_BATCH_SIZE = 64;
    private static final int ERR_PARSE = -32700;
    private static final int ERR_INVALID_REQUEST = -32600;
    private static final int ERR_METHOD_NOT_FOUND = -32601;
    private static final int ERR_UNAUTHORIZED = -32001;
    private static final int ERR_INTERNAL = -32000;

    private static final JsonObject AUTH_FAIL_SENTINEL = new JsonObject();
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.sse");

    private final int configuredPort;
    private final Supplier<String> tokenSupplier;
    private final EventBusStream eventBus;
    private final MindContext context;
    private final int eventQueueCapacity;
    private volatile TokenBytes cachedToken;

    private final AtomicBoolean running = new AtomicBoolean(false);
    private final AtomicLong clientIdGen = new AtomicLong(0L);
    private final LongAdder totalConnections = new LongAdder();
    private final LongAdder totalRequests = new LongAdder();
    private final LongAdder totalEventsPushed = new LongAdder();
    private final LongAdder totalEventsDropped = new LongAdder();
    private final Set<ClientConnection> clients = ConcurrentHashMap.newKeySet();

    private ServerSocket serverSocket;
    private ExecutorService executor;
    private Thread acceptThread;
    private volatile int boundPort = -1;

    public TcpNdjsonServer(String token, EventBusStream eventBus) {
        this(DEFAULT_PORT, staticToken(token), eventBus, MindContext.get(), DEFAULT_EVENT_QUEUE_CAPACITY);
    }

    public TcpNdjsonServer(int port, String token, EventBusStream eventBus) {
        this(port, staticToken(token), eventBus, MindContext.get(), DEFAULT_EVENT_QUEUE_CAPACITY);
    }

    public TcpNdjsonServer(int port, Supplier<String> tokenSupplier, EventBusStream eventBus) {
        this(port, tokenSupplier, eventBus, MindContext.get(), DEFAULT_EVENT_QUEUE_CAPACITY);
    }

    public TcpNdjsonServer(
            int port,
            Supplier<String> tokenSupplier,
            EventBusStream eventBus,
            MindContext context,
            int eventQueueCapacity
    ) {
        if (port < 0 || port > 65535) {
            throw new IllegalArgumentException("port must be in 0..65535, got " + port);
        }
        if (tokenSupplier == null) {
            throw new IllegalArgumentException("tokenSupplier must not be null");
        }
        if (eventQueueCapacity < 1) {
            throw new IllegalArgumentException("eventQueueCapacity must be >= 1, got " + eventQueueCapacity);
        }
        this.configuredPort = port;
        this.tokenSupplier = tokenSupplier;
        this.eventBus = eventBus;
        this.context = context != null ? context : MindContext.get();
        this.eventQueueCapacity = eventQueueCapacity;
    }

    private static Supplier<String> staticToken(String token) {
        if (token == null || token.isBlank()) {
            throw new IllegalArgumentException("Bearer token must not be blank");
        }
        final String expected = token;
        return () -> expected;
    }

    public void register() {
        register(this.context);
    }

    public void register(MindContext ctx) {
        if (ctx != null) {
            ctx.registerService(TcpNdjsonServer.class, this);
        }
    }

    public synchronized void start() throws IOException {
        if (running.get()) {
            return;
        }
        String initialToken = tokenSupplier.get();
        if (initialToken == null || initialToken.isBlank()) {
            throw new IllegalStateException("Cannot start TcpNdjsonServer without a non-blank Bearer token");
        }

        InetAddress loopback = InetAddress.getByName("127.0.0.1");
        ServerSocket ss = new ServerSocket(configuredPort, 50, loopback);
        this.serverSocket = ss;
        this.boundPort = ss.getLocalPort();
        this.executor = Executors.newThreadPerTaskExecutor(
                Thread.ofVirtual().name("oalgomind-ndjson-", 0).factory());
        this.running.set(true);
        this.context.registerService(TcpNdjsonServer.class, this);
        this.acceptThread = Thread.ofVirtual()
                .name("oalgomind-ndjson-accept")
                .start(() -> acceptLoop(ss));
        LOG.info("[oalgomind.sse] TCP NDJSON server listening on 127.0.0.1:{}", this.boundPort);
    }

    public synchronized void stop() {
        if (!running.compareAndSet(true, false)) {
            return;
        }
        ServerSocket ss = this.serverSocket;
        this.serverSocket = null;
        if (ss != null) {
            try {
                ss.close();
            } catch (IOException ignored) {
            }
        }
        for (ClientConnection conn : clients) {
            conn.close();
        }
        clients.clear();

        ExecutorService exec = this.executor;
        this.executor = null;
        if (exec != null) {
            exec.shutdownNow();
            try {
                exec.awaitTermination(2, TimeUnit.SECONDS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
        Thread at = this.acceptThread;
        this.acceptThread = null;
        if (at != null && at != Thread.currentThread()) {
            at.interrupt();
        }
        this.boundPort = -1;
    }

    @Override
    public void close() {
        stop();
    }

    public int port() {
        return boundPort > 0 ? boundPort : configuredPort;
    }

    public boolean isRunning() {
        return running.get();
    }

    public int activeClientCount() {
        return clients.size();
    }

    public JsonObject stats() {
        JsonObject o = JsonUtil.ok();
        o.addProperty("running", running.get());
        o.addProperty("host", "127.0.0.1");
        o.addProperty("port", port());
        o.addProperty("activeClients", clients.size());
        o.addProperty("totalConnections", totalConnections.sum());
        o.addProperty("totalRequests", totalRequests.sum());
        o.addProperty("totalEventsPushed", totalEventsPushed.sum());
        o.addProperty("totalEventsDropped", totalEventsDropped.sum());
        return o;
    }

    private void acceptLoop(ServerSocket ss) {
        while (running.get() && !ss.isClosed()) {
            try {
                Socket socket = ss.accept();
                if (!running.get()) {
                    safeClose(socket);
                    return;
                }
                socket.setTcpNoDelay(true);
                socket.setSoTimeout(PRE_AUTH_TIMEOUT_MS);

                long id = clientIdGen.incrementAndGet();
                ClientConnection conn = new ClientConnection(id, socket);
                clients.add(conn);
                totalConnections.increment();

                ExecutorService exec = this.executor;
                if (exec == null) {
                    conn.close();
                    return;
                }
                exec.execute(conn::run);
            } catch (SocketException e) {
                if (running.get()) {
                    LOG.debug("[oalgomind.sse] Accept socket closed: {}", e.toString());
                }
                return;
            } catch (IOException e) {
                if (running.get()) {
                    LOG.warn("[oalgomind.sse] Accept error: {}", e.toString());
                }
            }
        }
    }

    private boolean verifyToken(String candidate) {
        if (candidate == null || candidate.isBlank()) {
            return false;
        }
        String expected = tokenSupplier.get();
        if (expected == null || expected.isBlank()) {
            return false;
        }
        byte[] expectedBytes = resolveExpectedTokenBytes(expected);
        return MessageDigest.isEqual(
                expectedBytes,
                candidate.getBytes(StandardCharsets.UTF_8)
        );
    }

    private byte[] resolveExpectedTokenBytes(String expected) {
        TokenBytes cur = cachedToken;
        if (cur != null && cur.raw.equals(expected)) {
            return cur.utf8;
        }
        byte[] bytes = expected.getBytes(StandardCharsets.UTF_8);
        cachedToken = new TokenBytes(expected, bytes);
        return bytes;
    }

    private EventBusStream resolveEventBus() {
        if (eventBus != null) {
            return eventBus;
        }
        return context.findService(EventBusStream.class).orElse(null);
    }

    private static void safeClose(Socket s) {
        try {
            s.close();
        } catch (IOException ignored) {
        }
    }

    private static JsonElement safeCopyId(JsonElement id) {
        if (id == null || id.isJsonNull()) {
            return JsonNull.INSTANCE;
        }
        // JsonPrimitive is immutable in Gson; skip deepCopy() on the common string/number ID path.
        return id.isJsonPrimitive() ? id : id.deepCopy();
    }

    private static JsonObject jsonRpcSuccess(JsonElement id, JsonObject result) {
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", "2.0");
        resp.add("id", safeCopyId(id));
        resp.add("result", result != null ? result : JsonUtil.ok());
        return resp;
    }

    private static JsonObject jsonRpcError(JsonElement id, int code, String message) {
        JsonObject err = new JsonObject();
        err.addProperty("code", code);
        err.addProperty("message", message != null ? message : "error");
        JsonObject resp = new JsonObject();
        resp.addProperty("jsonrpc", "2.0");
        resp.add("id", safeCopyId(id));
        resp.add("error", err);
        return resp;
    }

    private static JsonObject controlError(JsonElement id, String code, String message) {
        JsonObject resp = JsonUtil.err(code, message);
        if (id != null && !id.isJsonNull()) {
            resp.add("id", safeCopyId(id));
        }
        return resp;
    }

    private static byte[] serializeEventFrameNdjson(MindEvent event) {
        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(256);
        try {
            JsonRpcDispatcher.appendMindEventJson(sb, event, true, false);
            sb.append('\n');
            return JsonRpcDispatcher.encodeUtf8(sb);
        } finally {
            JsonRpcDispatcher.releaseStringBuilder(sb);
        }
    }

    private record TokenBytes(String raw, byte[] utf8) {
    }

    private static final class LineTooLongException extends IOException {
        private static final long serialVersionUID = 1L;

        LineTooLongException(String message) {
            super(message);
        }
    }

    /**
     * Unsynchronized chunked UTF-8 NDJSON line reader reusing per-connection read &amp; line buffers
     * to avoid {@code ByteArrayOutputStream} per-byte synchronization and reallocations.
     */
    private static final class NdjsonLineReader {
        private static final int READ_BUF_SIZE = 8192;
        private static final int INITIAL_LINE_BUF_SIZE = 512;
        private static final int MAX_RETAINED_LINE_BUF = 8192;

        private final InputStream in;
        private final byte[] readBuf = new byte[READ_BUF_SIZE];
        private int readPos;
        private int readLimit;
        private byte[] lineBuf = new byte[INITIAL_LINE_BUF_SIZE];

        NdjsonLineReader(InputStream in) {
            this.in = in;
        }

        String readLine(int maxBytes) throws IOException {
            int lineLen = 0;
            boolean sawAnyByte = false;
            while (true) {
                if (readPos >= readLimit) {
                    int n = in.read(readBuf, 0, readBuf.length);
                    if (n == -1) {
                        if (!sawAnyByte) {
                            return null;
                        }
                        break;
                    }
                    readPos = 0;
                    readLimit = n;
                }
                int start = readPos;
                int limit = readLimit;
                int i = start;
                while (i < limit) {
                    byte b = readBuf[i];
                    if (b == '\n' || b == '\r') {
                        break;
                    }
                    i++;
                }
                int span = i - start;
                if (span > 0) {
                    sawAnyByte = true;
                    if (lineLen + span > maxBytes) {
                        readPos = i;
                        throw new LineTooLongException("Line exceeded " + maxBytes + " bytes");
                    }
                    ensureLineCapacity(lineLen + span);
                    System.arraycopy(readBuf, start, lineBuf, lineLen, span);
                    lineLen += span;
                }
                if (i < limit) {
                    byte delim = readBuf[i];
                    readPos = i + 1;
                    sawAnyByte = true;
                    if (delim == '\n') {
                        break;
                    }
                    // '\r' skipped (matches original readBoundedUtf8Line).
                } else {
                    readPos = limit;
                }
            }
            String result = new String(lineBuf, 0, lineLen, StandardCharsets.UTF_8);
            if (lineBuf.length > MAX_RETAINED_LINE_BUF) {
                lineBuf = new byte[INITIAL_LINE_BUF_SIZE];
            }
            return result;
        }

        private void ensureLineCapacity(int required) {
            if (required <= lineBuf.length) {
                return;
            }
            int newCap = Math.max(required, lineBuf.length << 1);
            lineBuf = Arrays.copyOf(lineBuf, newCap);
        }
    }

    private final class ClientConnection implements AutoCloseable {
        private static final int WRITER_RUNNING = 0;
        private static final int WRITER_PARKED = 1;
        private static final int WRITER_CLOSED = 2;

        private final long id;
        private final Socket socket;

        private final ArrayDeque<byte[]> responseQueue = new ArrayDeque<>(16);
        private final byte[][] eventRing;
        private final int eventRingMask;
        private int eventHead;
        private int eventSize;
        private volatile int queuedItemsHint;

        private final ReentrantLock writeLock = new ReentrantLock();
        private final AtomicInteger writerState = new AtomicInteger(WRITER_RUNNING);
        private final AtomicBoolean closed = new AtomicBoolean(false);
        private final Object subLock = new Object();
        private final Object ioLock = new Object();

        private volatile boolean authenticated = false;
        private volatile AutoCloseable subscription;
        private volatile long lastSentSeq = 0L;
        private boolean deferEventFlush = false;
        private final ArrayDeque<MindEvent> deferredEvents = new ArrayDeque<>();
        private volatile OutputStream out;
        private volatile Thread writerThread;

        ClientConnection(long id, Socket socket) {
            this.id = id;
            this.socket = socket;
            int backing = EventBusStream.nextPowerOfTwo(eventQueueCapacity);
            this.eventRing = new byte[backing][];
            this.eventRingMask = backing - 1;
        }

        void run() {
            try (InputStream rawIn = socket.getInputStream();
                 OutputStream rawOut = new BufferedOutputStream(socket.getOutputStream(), 8192)) {
                this.out = rawOut;
                Thread wt = Thread.ofVirtual()
                        .name("oalgomind-ndjson-writer-" + id)
                        .unstarted(this::writerLoop);
                this.writerThread = wt;
                if (closed.get()) {
                    return;
                }
                wt.start();

                NdjsonLineReader reader = new NdjsonLineReader(rawIn);
                while (!closed.get() && running.get()) {
                    String line;
                    try {
                        line = reader.readLine(MAX_LINE_BYTES);
                    } catch (SocketTimeoutException e) {
                        if (!authenticated) {
                            enqueueResponseSync(controlError(null, "AUTH_TIMEOUT", "Authentication timed out"));
                            return;
                        }
                        continue;
                    } catch (LineTooLongException e) {
                        enqueueResponseSync(controlError(null, "LINE_TOO_LONG", e.getMessage()));
                        return;
                    }
                    if (line == null) {
                        return;
                    }
                    if (line.isBlank()) {
                        continue;
                    }
                    if (!handleLine(line)) {
                        return;
                    }
                }
            } catch (EOFException | SocketException ignored) {
                // Client disconnected cleanly.
            } catch (IOException ignored) {
                // Stream closed.
            } catch (Throwable t) {
                if (!closed.get()) {
                    LOG.debug("[oalgomind.sse] NDJSON client {} error: {}", id, t.toString());
                }
            } finally {
                close();
            }
        }

        private boolean handleLine(String line) {
            JsonElement parsed;
            try {
                parsed = JsonParser.parseString(line);
            } catch (JsonSyntaxException e) {
                enqueueResponse(jsonRpcError(null, ERR_PARSE, "Parse error: " + e.getMessage()));
                return true;
            }

            if (parsed.isJsonArray()) {
                JsonArray batch = parsed.getAsJsonArray();
                if (batch.isEmpty()) {
                    enqueueResponse(jsonRpcError(null, ERR_INVALID_REQUEST, "Empty batch request"));
                    return true;
                }
                int sz = batch.size();
                JsonArray responses = new JsonArray(sz);
                boolean subscribedInBatch = false;
                try {
                    for (int i = 0; i < sz; i++) {
                        JsonElement el = batch.get(i);
                        if (!el.isJsonObject()) {
                            responses.add(jsonRpcError(null, ERR_INVALID_REQUEST, "Invalid batch entry"));
                            continue;
                        }
                        JsonObject reqObj = el.getAsJsonObject();
                        String m = JsonUtil.getString(reqObj, "cmd", JsonUtil.getString(reqObj, "method", ""));
                        if ("subscribe".equals(m) || "events.subscribe".equals(m)) {
                            synchronized (subLock) {
                                deferEventFlush = true;
                            }
                            subscribedInBatch = true;
                        }
                        JsonObject single = handleObject(reqObj, true);
                        if (single == AUTH_FAIL_SENTINEL) {
                            return false;
                        }
                        if (single != null) {
                            responses.add(single);
                        }
                    }
                    if (!responses.isEmpty()) {
                        enqueueResponseBytes(JsonRpcDispatcher.toUtf8BytesWithNewline(responses, false));
                    }
                } finally {
                    if (subscribedInBatch) {
                        flushDeferredEvents();
                    }
                }
                return true;
            }

            if (!parsed.isJsonObject()) {
                enqueueResponse(jsonRpcError(null, ERR_INVALID_REQUEST, "Expected JSON object or array"));
                return true;
            }

            JsonObject resp = handleObject(parsed.getAsJsonObject(), false);
            if (resp == AUTH_FAIL_SENTINEL) {
                return false;
            }
            if (resp != null) {
                enqueueResponse(resp);
            }
            return true;
        }

        private JsonObject handleObject(JsonObject req, boolean inBatch) {
            JsonElement verEl = req.get("jsonrpc");
            boolean isJsonRpc = verEl != null && verEl.isJsonPrimitive()
                    && "2.0".equals(verEl.getAsString());
            JsonElement id = req.get("id");
            boolean hasId = id != null;

            // Validate token whenever provided; require it until the connection is authenticated.
            JsonElement tokenEl = req.get("token");
            if (tokenEl != null) {
                String provided = tokenEl.isJsonNull() ? null : JsonUtil.getString(req, "token", null);
                if (!verifyToken(provided)) {
                    JsonObject err = isJsonRpc
                            ? jsonRpcError(id, ERR_UNAUTHORIZED, "Invalid Bearer token")
                            : controlError(id, "UNAUTHORIZED", "Invalid Bearer token");
                    enqueueResponseSync(err);
                    return AUTH_FAIL_SENTINEL;
                }
                if (!authenticated) {
                    authenticated = true;
                    try {
                        socket.setSoTimeout(0);
                    } catch (SocketException ignored) {
                    }
                }
            } else if (!authenticated) {
                JsonObject err = isJsonRpc
                        ? jsonRpcError(id, ERR_UNAUTHORIZED, "Bearer token required")
                        : controlError(id, "UNAUTHORIZED", "Bearer token required");
                enqueueResponseSync(err);
                return AUTH_FAIL_SENTINEL;
            }

            String method = JsonUtil.getString(req, "cmd", null);
            boolean usedCmdField = (method != null && !method.isBlank());
            if (!usedCmdField) {
                method = JsonUtil.getString(req, "method", null);
            }

            // Allow auth-only handshake: {"token":"..."}
            if (method == null || method.isBlank()) {
                if (tokenEl != null) {
                    JsonObject ok = JsonUtil.ok();
                    ok.addProperty("authenticated", true);
                    return isJsonRpc ? jsonRpcSuccess(id, ok) : ok;
                }
                return isJsonRpc
                        ? jsonRpcError(id, ERR_INVALID_REQUEST, "Missing 'cmd' or 'method'")
                        : controlError(id, "INVALID_REQUEST", "Missing 'cmd' or 'method'");
            }

            totalRequests.increment();
            JsonObject params = extractParams(req, usedCmdField);

            if ("auth".equals(method)) {
                JsonObject ok = JsonUtil.ok();
                ok.addProperty("authenticated", true);
                return isJsonRpc ? jsonRpcSuccess(id, ok) : ok;
            }
            if ("subscribe".equals(method) || "events.subscribe".equals(method)) {
                return handleSubscribe(req, params, isJsonRpc, hasId, id, inBatch);
            }
            if ("unsubscribe".equals(method) || "events.unsubscribe".equals(method)) {
                unsubscribe();
                JsonObject ok = JsonUtil.ok();
                ok.addProperty("unsubscribed", true);
                return formatResponse(isJsonRpc, hasId, id, ok);
            }

            Optional<RpcHandler> handlerOpt = context.getRpc(method);
            if (handlerOpt.isEmpty()) {
                if (isJsonRpc && !hasId) {
                    return null;
                }
                return isJsonRpc
                        ? jsonRpcError(id, ERR_METHOD_NOT_FOUND, "Unknown method: " + method)
                        : controlError(id, "METHOD_NOT_FOUND", "Unknown method: " + method);
            }

            try {
                JsonObject result = handlerOpt.get().handle(params);
                if (isJsonRpc && !hasId) {
                    return null;
                }
                JsonObject body = result != null ? result : JsonUtil.ok();
                if (!isJsonRpc && id != null && !id.isJsonNull() && body.get("id") == null) {
                    body = body.deepCopy();
                    body.add("id", safeCopyId(id));
                }
                return isJsonRpc ? jsonRpcSuccess(id, body) : body;
            } catch (Throwable t) {
                if (isJsonRpc && !hasId) {
                    return null;
                }
                String msg = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
                return isJsonRpc
                        ? jsonRpcError(id, ERR_INTERNAL, msg)
                        : controlError(id, "INTERNAL_ERROR", msg);
            }
        }

        private JsonObject formatResponse(boolean isJsonRpc, boolean hasId, JsonElement id, JsonObject result) {
            if (isJsonRpc && !hasId) {
                return null;
            }
            if (isJsonRpc) {
                if (JsonUtil.getBool(result, "ok", true)) {
                    return jsonRpcSuccess(id, result);
                }
                return jsonRpcError(id, ERR_INTERNAL, JsonUtil.getString(result, "error", "error"));
            }
            if (id != null && !id.isJsonNull() && result.get("id") == null) {
                JsonObject copy = result.deepCopy();
                copy.add("id", safeCopyId(id));
                return copy;
            }
            return result;
        }

        private JsonObject extractParams(JsonObject req, boolean usedCmdField) {
            String primary = usedCmdField ? "args" : "params";
            String secondary = usedCmdField ? "params" : "args";
            JsonElement first = req.get(primary);
            if (first != null && first.isJsonObject()) {
                return first.getAsJsonObject();
            }
            JsonElement second = req.get(secondary);
            if (second != null && second.isJsonObject()) {
                return second.getAsJsonObject();
            }
            return new JsonObject();
        }

        private JsonObject handleSubscribe(
                JsonObject req,
                JsonObject params,
                boolean isJsonRpc,
                boolean hasId,
                JsonElement id,
                boolean inBatch
        ) {
            EventBusStream bus = resolveEventBus();
            if (bus == null) {
                JsonObject err = JsonUtil.err("UNAVAILABLE", "EventBusStream is not registered");
                return formatResponse(isJsonRpc, hasId, id, err);
            }

            Set<String> topics = EventBusStream.extractTopics(params);
            if (topics.isEmpty() && (req.get("topics") != null || req.get("topic") != null)) {
                topics = EventBusStream.extractTopics(req);
            }
            boolean hasSince = params.get("since") != null || params.get("sinceSeq") != null
                    || req.get("since") != null || req.get("sinceSeq") != null;
            long sinceSeq = Math.max(0L, JsonUtil.getLong(params, "since",
                    JsonUtil.getLong(params, "sinceSeq",
                            JsonUtil.getLong(req, "since",
                                    JsonUtil.getLong(req, "sinceSeq", 0L)))));

            synchronized (subLock) {
                if (closed.get() || !running.get()) {
                    return null;
                }
                unsubscribeLocked();
                long watermark = bus.latestSeq();
                this.lastSentSeq = hasSince ? sinceSeq : watermark;

                final Set<String> activeTopics = topics;
                AutoCloseable sub = bus.subscribe(activeTopics, this::enqueueEvent);
                this.subscription = sub;
                if (closed.get() || !running.get()) {
                    unsubscribeLocked();
                    return null;
                }

                JsonArray topicsArr = new JsonArray(activeTopics.size());
                for (String t : activeTopics) {
                    topicsArr.add(t);
                }

                JsonObject ack = JsonUtil.ok();
                ack.addProperty("subscribed", true);
                ack.add("topics", topicsArr);
                ack.addProperty("since", hasSince ? sinceSeq : watermark);
                JsonObject formattedAck = formatResponse(isJsonRpc, hasId, id, ack);

                // For single requests, enqueue ack into responseQueue BEFORE any replay/live
                // event can enter eventRing (subLock also holds back live enqueueEvent calls).
                if (!inBatch && formattedAck != null) {
                    enqueueResponse(formattedAck);
                }

                if (hasSince) {
                    List<MindEvent> replay = bus.recent(sinceSeq, activeTopics, bus.capacity());
                    for (int i = 0; i < replay.size(); i++) {
                        MindEvent ev = replay.get(i);
                        if (ev.seq() <= this.lastSentSeq) {
                            continue;
                        }
                        this.lastSentSeq = ev.seq();
                        if (inBatch) {
                            bufferDeferredEventLocked(ev);
                        } else {
                            enqueueEventFrame(ev);
                        }
                    }
                }
                return inBatch ? formattedAck : null;
            }
        }

        private void bufferDeferredEventLocked(MindEvent event) {
            while (deferredEvents.size() >= eventQueueCapacity) {
                deferredEvents.pollFirst();
                totalEventsDropped.increment();
            }
            deferredEvents.addLast(event);
        }

        private void flushDeferredEvents() {
            synchronized (subLock) {
                deferEventFlush = false;
                while (!deferredEvents.isEmpty()) {
                    MindEvent ev = deferredEvents.pollFirst();
                    if (this.subscription != null && ev != null) {
                        enqueueEventFrame(ev);
                    }
                }
                deferredEvents.clear();
            }
        }

        private void enqueueEvent(MindEvent event) {
            if (closed.get()) {
                return;
            }
            synchronized (subLock) {
                if (this.subscription == null || event.seq() <= this.lastSentSeq) {
                    return;
                }
                this.lastSentSeq = event.seq();
                if (deferEventFlush) {
                    bufferDeferredEventLocked(event);
                } else {
                    enqueueEventFrame(event);
                }
            }
        }

        private void enqueueEventFrame(MindEvent event) {
            byte[] frame = serializeEventFrameNdjson(event);
            boolean dropped = false;
            writeLock.lock();
            try {
                if (closed.get()) {
                    return;
                }
                if (eventSize == eventQueueCapacity) {
                    eventRing[eventHead] = null;
                    eventHead = (eventHead + 1) & eventRingMask;
                    eventSize--;
                    dropped = true;
                }
                eventRing[(eventHead + eventSize) & eventRingMask] = frame;
                eventSize++;
                queuedItemsHint = responseQueue.size() + eventSize;
            } finally {
                writeLock.unlock();
            }
            if (dropped) {
                totalEventsDropped.increment();
            }
            signalWriter();
        }

        private void enqueueResponse(JsonObject obj) {
            enqueueResponseBytes(JsonRpcDispatcher.toUtf8BytesWithNewline(obj, false));
        }

        private void enqueueResponseBytes(byte[] bytes) {
            writeLock.lock();
            try {
                if (closed.get()) {
                    return;
                }
                responseQueue.addLast(bytes);
                queuedItemsHint = responseQueue.size() + eventSize;
            } finally {
                writeLock.unlock();
            }
            signalWriter();
        }

        private void signalWriter() {
            if (writerState.get() == WRITER_PARKED
                    && writerState.compareAndSet(WRITER_PARKED, WRITER_RUNNING)) {
                Thread wt = this.writerThread;
                if (wt != null) {
                    LockSupport.unpark(wt);
                }
            }
        }

        private void enqueueResponseSync(JsonObject obj) {
            OutputStream os = this.out;
            if (os == null) {
                return;
            }
            byte[] bytes = JsonRpcDispatcher.toUtf8BytesWithNewline(obj, false);
            synchronized (ioLock) {
                try {
                    os.write(bytes);
                    os.flush();
                } catch (IOException ignored) {
                }
            }
        }

        private void writerLoop() {
            byte[][] batch = new byte[WRITER_BATCH_SIZE][];
            boolean[] batchIsEvent = new boolean[WRITER_BATCH_SIZE];
            try {
                OutputStream os = this.out;
                if (os == null) {
                    return;
                }
                while (!closed.get() && !Thread.currentThread().isInterrupted()) {
                    int count = 0;
                    if (queuedItemsHint > 0) {
                        writeLock.lock();
                        try {
                            while (count < WRITER_BATCH_SIZE && !responseQueue.isEmpty()) {
                                batch[count] = responseQueue.pollFirst();
                                batchIsEvent[count] = false;
                                count++;
                            }
                            while (count < WRITER_BATCH_SIZE && eventSize > 0) {
                                int idx = eventHead;
                                batch[count] = eventRing[idx];
                                eventRing[idx] = null;
                                eventHead = (idx + 1) & eventRingMask;
                                eventSize--;
                                batchIsEvent[count] = true;
                                count++;
                            }
                            queuedItemsHint = responseQueue.size() + eventSize;
                        } finally {
                            writeLock.unlock();
                        }
                    }

                    if (count == 0) {
                        if (!writerState.compareAndSet(WRITER_RUNNING, WRITER_PARKED)) {
                            return;
                        }
                        if (queuedItemsHint > 0) {
                            writerState.compareAndSet(WRITER_PARKED, WRITER_RUNNING);
                            continue;
                        }
                        LockSupport.park(this);
                        writerState.compareAndSet(WRITER_PARKED, WRITER_RUNNING);
                        continue;
                    }

                    int pushedEvents = 0;
                    synchronized (ioLock) {
                        for (int i = 0; i < count; i++) {
                            byte[] frame = batch[i];
                            batch[i] = null;
                            if (frame != null) {
                                os.write(frame);
                                if (batchIsEvent[i]) {
                                    pushedEvents++;
                                }
                            }
                        }
                        os.flush();
                    }
                    if (pushedEvents > 0) {
                        totalEventsPushed.add(pushedEvents);
                    }
                }
            } catch (IOException ignored) {
                // Disconnected.
            } finally {
                close();
            }
        }

        private void unsubscribe() {
            synchronized (subLock) {
                unsubscribeLocked();
            }
        }

        private void unsubscribeLocked() {
            AutoCloseable sub = this.subscription;
            this.subscription = null;
            if (sub != null) {
                try {
                    sub.close();
                } catch (Exception ignored) {
                }
            }
            deferredEvents.clear();
            writeLock.lock();
            try {
                for (int i = 0; i < eventSize; i++) {
                    eventRing[(eventHead + i) & eventRingMask] = null;
                }
                eventHead = 0;
                eventSize = 0;
                queuedItemsHint = responseQueue.size();
            } finally {
                writeLock.unlock();
            }
        }

        @Override
        public void close() {
            if (!closed.compareAndSet(false, true)) {
                return;
            }
            writerState.set(WRITER_CLOSED);
            clients.remove(this);
            unsubscribe();
            writeLock.lock();
            try {
                responseQueue.clear();
                for (int i = 0; i < eventSize; i++) {
                    eventRing[(eventHead + i) & eventRingMask] = null;
                }
                eventHead = 0;
                eventSize = 0;
                queuedItemsHint = 0;
            } finally {
                writeLock.unlock();
            }
            safeClose(socket);
            Thread wt = this.writerThread;
            if (wt != null) {
                LockSupport.unpark(wt);
                if (wt != Thread.currentThread()) {
                    wt.interrupt();
                }
            }
        }
    }
}
