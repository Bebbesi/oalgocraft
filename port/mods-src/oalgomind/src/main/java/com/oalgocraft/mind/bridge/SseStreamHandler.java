package com.oalgocraft.mind.bridge;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.bridge.EventBusStream.BoundedDropOldestRing;
import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import java.io.IOException;
import java.io.OutputStream;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.LongAdder;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Server-Sent Events (SSE) {@link HttpHandler} for {@code /events}.
 *
 * <p>Supports topic filtering via {@code ?topics=log,chat,audio,error}, gap-free replay via
 * {@code ?since=<seq>} or the {@code Last-Event-ID} header, periodic {@code : keepalive}
 * comments, bounded drop-oldest circular ring buffers per client with batched flushing and
 * lock-free {@link java.util.concurrent.locks.LockSupport} wakeups, streaming zero-copy JSON
 * framing, and clean disconnect teardown on virtual threads so slow or stalled clients never
 * block the HTTP server or event bus.
 */
public final class SseStreamHandler implements HttpHandler, AutoCloseable {
    public static final long DEFAULT_KEEPALIVE_MS = 15_000L;
    public static final int DEFAULT_CLIENT_QUEUE_CAPACITY = 512;

    private static final int DRAIN_BATCH_SIZE = 64;
    private static final int FLUSH_THRESHOLD_CHARS = 32_768;
    private static final byte[] CONNECTED_FRAME = ": connected\n\n".getBytes(StandardCharsets.UTF_8);
    private static final byte[] KEEPALIVE_FRAME = ": keepalive\n\n".getBytes(StandardCharsets.UTF_8);
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.sse");

    private final EventBusStream eventBus;
    private final long keepAliveMs;
    private final long keepAliveNs;
    private final int clientQueueCapacity;
    private final Supplier<String> tokenSupplier;
    private volatile TokenBytes cachedToken;

    private final Set<ClientSession> activeClients = ConcurrentHashMap.newKeySet();
    private final AtomicLong clientIdGen = new AtomicLong(0L);
    private final LongAdder totalConnections = new LongAdder();
    private final LongAdder totalSent = new LongAdder();
    private final LongAdder totalDropped = new LongAdder();
    private final AtomicBoolean closed = new AtomicBoolean(false);

    public SseStreamHandler(EventBusStream eventBus) {
        this(eventBus, DEFAULT_KEEPALIVE_MS, DEFAULT_CLIENT_QUEUE_CAPACITY, null, MindContext.get());
    }

    public SseStreamHandler(EventBusStream eventBus, long keepAliveMs, int clientQueueCapacity) {
        this(eventBus, keepAliveMs, clientQueueCapacity, null, MindContext.get());
    }

    public SseStreamHandler(
            EventBusStream eventBus,
            long keepAliveMs,
            int clientQueueCapacity,
            Supplier<String> tokenSupplier,
            boolean autoRegister
    ) {
        this(eventBus, keepAliveMs, clientQueueCapacity, tokenSupplier, autoRegister ? MindContext.get() : null);
    }

    public SseStreamHandler(
            EventBusStream eventBus,
            long keepAliveMs,
            int clientQueueCapacity,
            Supplier<String> tokenSupplier,
            MindContext context
    ) {
        if (eventBus == null) {
            throw new IllegalArgumentException("eventBus must not be null");
        }
        if (keepAliveMs < 50L) {
            throw new IllegalArgumentException("keepAliveMs must be >= 50, got " + keepAliveMs);
        }
        if (clientQueueCapacity < 1) {
            throw new IllegalArgumentException("clientQueueCapacity must be >= 1, got " + clientQueueCapacity);
        }
        this.eventBus = eventBus;
        this.keepAliveMs = keepAliveMs;
        this.keepAliveNs = TimeUnit.MILLISECONDS.toNanos(keepAliveMs);
        this.clientQueueCapacity = clientQueueCapacity;
        this.tokenSupplier = tokenSupplier;
        if (context != null) {
            register(context);
        }
    }

    public void register() {
        register(MindContext.get());
    }

    public void register(MindContext ctx) {
        if (ctx != null) {
            ctx.registerService(SseStreamHandler.class, this);
        }
    }

    @Override
    public void handle(HttpExchange exchange) throws IOException {
        applyCorsIfLoopback(exchange);

        String method = exchange.getRequestMethod();
        if ("OPTIONS".equalsIgnoreCase(method)) {
            exchange.sendResponseHeaders(204, -1);
            exchange.close();
            return;
        }
        if (!"GET".equalsIgnoreCase(method)) {
            sendJsonError(exchange, 405, "METHOD_NOT_ALLOWED", "Only GET is supported on /events");
            return;
        }
        if (closed.get()) {
            sendJsonError(exchange, 503, "SHUTTING_DOWN", "SSE stream handler is closed");
            return;
        }
        if (!isAuthorized(exchange)) {
            sendJsonError(exchange, 401, "UNAUTHORIZED", "Valid Bearer token required");
            return;
        }

        QueryOptions opts = parseQueryOptions(exchange);

        Headers respHeaders = exchange.getResponseHeaders();
        respHeaders.set("Content-Type", "text/event-stream; charset=utf-8");
        respHeaders.set("Cache-Control", "no-cache, no-transform");
        respHeaders.set("Connection", "keep-alive");
        respHeaders.set("X-Accel-Buffering", "no");

        // Chunked response encoding (0) lets us flush frames continuously until disconnect.
        exchange.sendResponseHeaders(200, 0L);

        long id = clientIdGen.incrementAndGet();
        ClientSession session = new ClientSession(
                id,
                exchange,
                opts.topics,
                opts.hasSince,
                opts.sinceSeq,
                clientQueueCapacity
        );
        activeClients.add(session);
        totalConnections.increment();
        if (closed.get()) {
            session.close();
            return;
        }
        session.start();
    }

    public int activeClientCount() {
        return activeClients.size();
    }

    public long totalConnections() {
        return totalConnections.sum();
    }

    public long totalSent() {
        return totalSent.sum();
    }

    public long totalDropped() {
        return totalDropped.sum();
    }

    public JsonObject stats() {
        JsonObject o = JsonUtil.ok();
        o.addProperty("activeClients", activeClients.size());
        o.addProperty("totalConnections", totalConnections.sum());
        o.addProperty("totalSent", totalSent.sum());
        o.addProperty("totalDropped", totalDropped.sum());
        o.addProperty("keepAliveMs", keepAliveMs);
        o.addProperty("clientQueueCapacity", clientQueueCapacity);
        o.addProperty("closed", closed.get());
        return o;
    }

    @Override
    public void close() {
        if (!closed.compareAndSet(false, true)) {
            return;
        }
        for (ClientSession session : activeClients) {
            session.close();
        }
        activeClients.clear();
    }

    private boolean isAuthorized(HttpExchange exchange) {
        if (tokenSupplier == null) {
            return true;
        }
        String expected = tokenSupplier.get();
        if (expected == null || expected.isBlank()) {
            return false;
        }
        String candidate = extractToken(exchange);
        if (candidate == null || candidate.isBlank()) {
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

    private static String extractToken(HttpExchange exchange) {
        Headers headers = exchange.getRequestHeaders();
        String auth = headers.getFirst("Authorization");
        if (auth != null && auth.regionMatches(true, 0, "Bearer ", 0, 7)) {
            return auth.substring(7).trim();
        }
        String headerToken = headers.getFirst("X-OalgoMind-Token");
        if (headerToken != null && !headerToken.isBlank()) {
            return headerToken.trim();
        }
        String rawQuery = exchange.getRequestURI().getRawQuery();
        if (rawQuery != null && !rawQuery.isEmpty()) {
            int len = rawQuery.length();
            int pos = 0;
            while (pos < len) {
                int amp = rawQuery.indexOf('&', pos);
                int end = amp < 0 ? len : amp;
                int eq = rawQuery.indexOf('=', pos);
                if (eq > pos && eq < end) {
                    String k = urlDecodeIfNeeded(rawQuery.substring(pos, eq));
                    if ("token".equals(k)) {
                        return urlDecodeIfNeeded(rawQuery.substring(eq + 1, end)).trim();
                    }
                }
                if (amp < 0) {
                    break;
                }
                pos = amp + 1;
            }
        }
        return null;
    }

    private static void applyCorsIfLoopback(HttpExchange exchange) {
        Headers resp = exchange.getResponseHeaders();
        if (resp.containsKey("Access-Control-Allow-Origin")) {
            return;
        }
        String origin = exchange.getRequestHeaders().getFirst("Origin");
        if (isLoopbackOrigin(origin)) {
            resp.set("Access-Control-Allow-Origin", origin);
            resp.set("Vary", "Origin");
            resp.set("Access-Control-Allow-Headers", "Authorization, Content-Type, Last-Event-ID, X-OalgoMind-Token");
            resp.set("Access-Control-Allow-Methods", "GET, OPTIONS");
        }
    }

    private static boolean isLoopbackOrigin(String origin) {
        if (origin == null || origin.isBlank()) {
            return false;
        }
        int len = origin.length();
        if (origin.regionMatches(true, 0, "http://127.0.0.1", 0, 16)) {
            return len == 16 || origin.charAt(16) == ':';
        }
        if (origin.regionMatches(true, 0, "http://localhost", 0, 16)) {
            return len == 16 || origin.charAt(16) == ':';
        }
        return false;
    }

    private static void sendJsonError(HttpExchange exchange, int status, String code, String message)
            throws IOException {
        byte[] body = JsonRpcDispatcher.formatErrorJsonUtf8(code, message);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, body.length);
        try (OutputStream os = exchange.getResponseBody()) {
            os.write(body);
        } finally {
            exchange.close();
        }
    }

    private static QueryOptions parseQueryOptions(HttpExchange exchange) {
        Set<String> topics = null;
        boolean wildcard = false;
        boolean hasSince = false;
        long sinceSeq = 0L;

        String rawQuery = exchange.getRequestURI().getRawQuery();
        if (rawQuery != null && !rawQuery.isEmpty()) {
            int len = rawQuery.length();
            int pos = 0;
            while (pos < len) {
                int amp = rawQuery.indexOf('&', pos);
                int end = amp < 0 ? len : amp;
                if (end > pos) {
                    int eq = rawQuery.indexOf('=', pos);
                    boolean hasEq = eq >= pos && eq < end;
                    String key = urlDecodeIfNeeded(rawQuery.substring(pos, hasEq ? eq : end));
                    String val = hasEq ? urlDecodeIfNeeded(rawQuery.substring(eq + 1, end)) : "";
                    if ("topics".equals(key) || "topic".equals(key)) {
                        Set<String> parsed = EventBusStream.parseTopics(val);
                        if (parsed.isEmpty() && containsWildcard(val)) {
                            wildcard = true;
                        } else if (!parsed.isEmpty()) {
                            if (topics == null) {
                                topics = new LinkedHashSet<>(parsed);
                            } else {
                                topics.addAll(parsed);
                            }
                        }
                    } else if ("since".equals(key) || "sinceSeq".equals(key)) {
                        Long parsed = tryParseLong(val);
                        if (parsed != null) {
                            hasSince = true;
                            sinceSeq = Math.max(0L, parsed);
                        }
                    }
                }
                if (amp < 0) {
                    break;
                }
                pos = amp + 1;
            }
        }

        if (!hasSince) {
            String lastEventId = exchange.getRequestHeaders().getFirst("Last-Event-ID");
            Long parsed = tryParseLong(lastEventId);
            if (parsed != null) {
                hasSince = true;
                sinceSeq = Math.max(0L, parsed);
            }
        }

        Set<String> finalTopics = (wildcard || topics == null || topics.isEmpty())
                ? Collections.emptySet()
                : Collections.unmodifiableSet(topics);
        return new QueryOptions(finalTopics, hasSince, sinceSeq);
    }

    private static boolean containsWildcard(String raw) {
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        int len = raw.length();
        int start = 0;
        while (start <= len) {
            int comma = raw.indexOf(',', start);
            int end = comma < 0 ? len : comma;
            int s = start;
            int e = end;
            while (s < e && raw.charAt(s) <= ' ') {
                s++;
            }
            while (e > s && raw.charAt(e - 1) <= ' ') {
                e--;
            }
            int partLen = e - s;
            if ((partLen == 1 && raw.charAt(s) == '*')
                    || (partLen == 3 && raw.regionMatches(true, s, "all", 0, 3))) {
                return true;
            }
            if (comma < 0) {
                break;
            }
            start = comma + 1;
        }
        return false;
    }

    private static Long tryParseLong(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        try {
            return Long.parseLong(raw.trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static String urlDecodeIfNeeded(String value) {
        if (value.indexOf('%') < 0 && value.indexOf('+') < 0) {
            return value;
        }
        try {
            return URLDecoder.decode(value, StandardCharsets.UTF_8);
        } catch (IllegalArgumentException e) {
            return value;
        }
    }

    static byte[] formatSseFrame(MindEvent event) {
        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(256);
        try {
            appendSseFrame(sb, event);
            return JsonRpcDispatcher.encodeUtf8(sb);
        } finally {
            JsonRpcDispatcher.releaseStringBuilder(sb);
        }
    }

    private static void appendSseFrame(StringBuilder sb, MindEvent event) {
        String safeTopic = sanitizeEventName(event.topic());
        sb.append("id: ").append(event.seq()).append('\n');
        sb.append("event: ").append(safeTopic).append('\n');
        sb.append("data: ");
        JsonRpcDispatcher.appendMindEventJson(sb, event, false, false);
        sb.append("\n\n");
    }

    private static String sanitizeEventName(String topic) {
        if (topic == null || topic.isBlank()) {
            return "general";
        }
        int len = topic.length();
        int badIdx = -1;
        for (int i = 0; i < len; i++) {
            char c = topic.charAt(i);
            if (c == '\r' || c == '\n' || c == '\0') {
                badIdx = i;
                break;
            }
        }
        if (badIdx < 0) {
            return topic;
        }
        StringBuilder sb = new StringBuilder(len);
        sb.append(topic, 0, badIdx);
        for (int i = badIdx; i < len; i++) {
            char c = topic.charAt(i);
            sb.append((c == '\r' || c == '\n' || c == '\0') ? '_' : c);
        }
        return sb.toString();
    }

    private record QueryOptions(Set<String> topics, boolean hasSince, long sinceSeq) {
    }

    private record TokenBytes(String raw, byte[] utf8) {
    }

    private final class ClientSession implements AutoCloseable {
        private final long id;
        private final HttpExchange exchange;
        private final Set<String> topics;
        private final boolean hasSince;
        private final long sinceSeq;
        private final int maxQueue;

        private final BoundedDropOldestRing<MindEvent> ring;
        private final AtomicBoolean closed = new AtomicBoolean(false);

        private volatile AutoCloseable subscription;
        private volatile OutputStream out;
        private volatile Thread worker;

        ClientSession(
                long id,
                HttpExchange exchange,
                Set<String> topics,
                boolean hasSince,
                long sinceSeq,
                int maxQueue
        ) {
            this.id = id;
            this.exchange = exchange;
            this.topics = topics;
            this.hasSince = hasSince;
            this.sinceSeq = sinceSeq;
            this.maxQueue = maxQueue;
            this.ring = new BoundedDropOldestRing<>(maxQueue, totalDropped);
        }

        void start() {
            if (closed.get()) {
                return;
            }
            Thread t = Thread.ofVirtual()
                    .name("oalgomind-sse-client-" + id)
                    .unstarted(this::streamLoop);
            this.worker = t;
            this.ring.bindConsumerThread(t);
            if (closed.get()) {
                return;
            }
            t.start();
        }

        private void enqueue(MindEvent event) {
            if (closed.get()) {
                return;
            }
            ring.offer(event);
        }

        private void streamLoop() {
            Object[] batch = new Object[Math.min(DRAIN_BATCH_SIZE, Math.max(1, maxQueue))];
            try {
                OutputStream os = exchange.getResponseBody();
                this.out = os;
                os.write(CONNECTED_FRAME);
                os.flush();

                // Subscribe BEFORE reading recent() so no event can slip between replay and live stream.
                long startWatermark = eventBus.latestSeq();
                AutoCloseable sub = eventBus.subscribe(topics, this::enqueue);
                this.subscription = sub;
                if (closed.get() || SseStreamHandler.this.closed.get()) {
                    // Close the subscription directly in case close() already ran and flipped closed=true
                    // before this.subscription was published.
                    this.subscription = null;
                    try {
                        sub.close();
                    } catch (Exception ignored) {
                    }
                    return;
                }

                long lastSentSeq = hasSince ? sinceSeq : startWatermark;
                if (hasSince) {
                    List<MindEvent> replay = eventBus.recent(sinceSeq, topics, eventBus.capacity());
                    if (!replay.isEmpty()) {
                        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(
                                Math.min(FLUSH_THRESHOLD_CHARS, replay.size() * 192));
                        try {
                            int sentInChunk = 0;
                            for (int i = 0; i < replay.size(); i++) {
                                if (closed.get()) {
                                    return;
                                }
                                MindEvent ev = replay.get(i);
                                if (ev.seq() <= lastSentSeq) {
                                    continue;
                                }
                                appendSseFrame(sb, ev);
                                lastSentSeq = ev.seq();
                                sentInChunk++;
                                if (sb.length() >= FLUSH_THRESHOLD_CHARS) {
                                    os.write(JsonRpcDispatcher.encodeUtf8(sb));
                                    totalSent.add(sentInChunk);
                                    sentInChunk = 0;
                                    sb.setLength(0);
                                }
                            }
                            if (sb.length() > 0) {
                                os.write(JsonRpcDispatcher.encodeUtf8(sb));
                                totalSent.add(sentInChunk);
                            }
                        } finally {
                            JsonRpcDispatcher.releaseStringBuilder(sb);
                        }
                        os.flush();
                    }
                }

                long nextKeepAliveNs = System.nanoTime() + keepAliveNs;
                while (!closed.get() && !SseStreamHandler.this.closed.get()
                        && !Thread.currentThread().isInterrupted()) {
                    int drained = ring.drainInto(batch);
                    if (drained > 0) {
                        StringBuilder sb = JsonRpcDispatcher.acquireStringBuilder(drained * 192);
                        int sentCount = 0;
                        boolean wroteAny = false;
                        try {
                            for (int i = 0; i < drained; i++) {
                                MindEvent ev = (MindEvent) batch[i];
                                batch[i] = null;
                                if (ev == null || ev.seq() <= lastSentSeq) {
                                    continue;
                                }
                                appendSseFrame(sb, ev);
                                lastSentSeq = ev.seq();
                                sentCount++;
                                if (sb.length() >= FLUSH_THRESHOLD_CHARS) {
                                    os.write(JsonRpcDispatcher.encodeUtf8(sb));
                                    totalSent.add(sentCount);
                                    sentCount = 0;
                                    wroteAny = true;
                                    sb.setLength(0);
                                }
                            }
                            if (sb.length() > 0) {
                                os.write(JsonRpcDispatcher.encodeUtf8(sb));
                                totalSent.add(sentCount);
                                wroteAny = true;
                            }
                        } finally {
                            JsonRpcDispatcher.releaseStringBuilder(sb);
                        }
                        if (wroteAny) {
                            os.flush();
                            nextKeepAliveNs = System.nanoTime() + keepAliveNs;
                        }
                        continue;
                    }

                    long remainingNs = nextKeepAliveNs - System.nanoTime();
                    if (remainingNs <= 0L) {
                        os.write(KEEPALIVE_FRAME);
                        os.flush();
                        nextKeepAliveNs = System.nanoTime() + keepAliveNs;
                        continue;
                    }
                    ring.parkUntilAvailableNanos(remainingNs);
                }
            } catch (IOException ignored) {
                // Normal client disconnect / broken pipe.
            } catch (Throwable t) {
                if (!closed.get()) {
                    LOG.debug("[oalgomind.sse] SSE client {} error: {}", id, t.toString());
                }
            } finally {
                close();
            }
        }

        @Override
        public void close() {
            boolean firstClose = closed.compareAndSet(false, true);
            AutoCloseable sub = this.subscription;
            this.subscription = null;
            if (sub != null) {
                try {
                    sub.close();
                } catch (Exception ignored) {
                }
            }
            if (!firstClose) {
                return;
            }
            activeClients.remove(this);
            ring.close();

            OutputStream os = this.out;
            if (os != null) {
                try {
                    os.close();
                } catch (IOException ignored) {
                }
            }
            try {
                exchange.close();
            } catch (Exception ignored) {
            }

            Thread t = this.worker;
            if (t != null && t != Thread.currentThread()) {
                t.interrupt();
            }
        }
    }
}
