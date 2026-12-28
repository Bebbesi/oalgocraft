package com.oalgocraft.mind.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.sun.net.httpserver.Headers;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import java.io.IOException;
import java.io.OutputStream;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayDeque;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Server-Sent Events (SSE) {@link HttpHandler} for {@code /events}.
 *
 * <p>Supports topic filtering via {@code ?topics=log,chat,audio,error}, gap-free replay via
 * {@code ?since=<seq>} or the {@code Last-Event-ID} header, periodic {@code : keepalive}
 * comments, bounded drop-oldest per-client queues, and clean disconnect teardown on virtual
 * threads so slow or stalled clients never block the HTTP server or event bus.
 */
public final class SseStreamHandler implements HttpHandler, AutoCloseable {
    public static final long DEFAULT_KEEPALIVE_MS = 15_000L;
    public static final int DEFAULT_CLIENT_QUEUE_CAPACITY = 512;

    private static final byte[] CONNECTED_FRAME = ": connected\n\n".getBytes(StandardCharsets.UTF_8);
    private static final byte[] KEEPALIVE_FRAME = ": keepalive\n\n".getBytes(StandardCharsets.UTF_8);
    private static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.sse");

    private final EventBusStream eventBus;
    private final long keepAliveMs;
    private final int clientQueueCapacity;
    private final Supplier<String> tokenSupplier;

    private final Set<ClientSession> activeClients = ConcurrentHashMap.newKeySet();
    private final AtomicLong clientIdGen = new AtomicLong(0L);
    private final AtomicLong totalConnections = new AtomicLong(0L);
    private final AtomicLong totalSent = new AtomicLong(0L);
    private final AtomicLong totalDropped = new AtomicLong(0L);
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
        totalConnections.incrementAndGet();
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
        return totalConnections.get();
    }

    public long totalSent() {
        return totalSent.get();
    }

    public long totalDropped() {
        return totalDropped.get();
    }

    public JsonObject stats() {
        JsonObject o = JsonUtil.ok();
        o.addProperty("activeClients", activeClients.size());
        o.addProperty("totalConnections", totalConnections.get());
        o.addProperty("totalSent", totalSent.get());
        o.addProperty("totalDropped", totalDropped.get());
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
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                candidate.getBytes(StandardCharsets.UTF_8)
        );
    }

    private static String extractToken(HttpExchange exchange) {
        String auth = exchange.getRequestHeaders().getFirst("Authorization");
        if (auth != null && auth.regionMatches(true, 0, "Bearer ", 0, 7)) {
            return auth.substring(7).trim();
        }
        String headerToken = exchange.getRequestHeaders().getFirst("X-OalgoMind-Token");
        if (headerToken != null && !headerToken.isBlank()) {
            return headerToken.trim();
        }
        String rawQuery = exchange.getRequestURI().getRawQuery();
        if (rawQuery != null && !rawQuery.isEmpty()) {
            for (String pair : rawQuery.split("&")) {
                int eq = pair.indexOf('=');
                if (eq <= 0) {
                    continue;
                }
                String k = urlDecode(pair.substring(0, eq));
                if ("token".equals(k)) {
                    return urlDecode(pair.substring(eq + 1)).trim();
                }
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
        String lower = origin.toLowerCase(Locale.ROOT);
        return lower.equals("http://127.0.0.1")
                || lower.startsWith("http://127.0.0.1:")
                || lower.equals("http://localhost")
                || lower.startsWith("http://localhost:");
    }

    private static void sendJsonError(HttpExchange exchange, int status, String code, String message)
            throws IOException {
        byte[] body = GSON.toJson(JsonUtil.err(code, message)).getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, body.length);
        try (OutputStream os = exchange.getResponseBody()) {
            os.write(body);
        } finally {
            exchange.close();
        }
    }

    private static QueryOptions parseQueryOptions(HttpExchange exchange) {
        Set<String> topics = new LinkedHashSet<>();
        boolean wildcard = false;
        boolean hasSince = false;
        long sinceSeq = 0L;

        String rawQuery = exchange.getRequestURI().getRawQuery();
        if (rawQuery != null && !rawQuery.isEmpty()) {
            for (String pair : rawQuery.split("&")) {
                if (pair.isEmpty()) {
                    continue;
                }
                int eq = pair.indexOf('=');
                String key = eq >= 0 ? urlDecode(pair.substring(0, eq)) : urlDecode(pair);
                String val = eq >= 0 ? urlDecode(pair.substring(eq + 1)) : "";
                if ("topics".equals(key) || "topic".equals(key)) {
                    Set<String> parsed = EventBusStream.parseTopics(val);
                    if (parsed.isEmpty() && containsWildcard(val)) {
                        wildcard = true;
                    } else {
                        topics.addAll(parsed);
                    }
                } else if ("since".equals(key) || "sinceSeq".equals(key)) {
                    Long parsed = tryParseLong(val);
                    if (parsed != null) {
                        hasSince = true;
                        sinceSeq = Math.max(0L, parsed);
                    }
                }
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

        Set<String> finalTopics = (wildcard || topics.isEmpty())
                ? Collections.emptySet()
                : Collections.unmodifiableSet(topics);
        return new QueryOptions(finalTopics, hasSince, sinceSeq);
    }

    private static boolean containsWildcard(String raw) {
        if (raw == null) {
            return false;
        }
        for (String part : raw.split(",")) {
            String trimmed = part.trim().toLowerCase(Locale.ROOT);
            if ("*".equals(trimmed) || "all".equals(trimmed)) {
                return true;
            }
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

    private static String urlDecode(String value) {
        try {
            return URLDecoder.decode(value, StandardCharsets.UTF_8);
        } catch (IllegalArgumentException e) {
            return value;
        }
    }

    static byte[] formatSseFrame(MindEvent event) {
        String safeTopic = sanitizeEventName(event.topic());
        String json = GSON.toJson(event.toJson());
        StringBuilder sb = new StringBuilder(json.length() + safeTopic.length() + 40);
        sb.append("id: ").append(event.seq()).append('\n');
        sb.append("event: ").append(safeTopic).append('\n');
        sb.append("data: ").append(json).append("\n\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static String sanitizeEventName(String topic) {
        if (topic == null || topic.isBlank()) {
            return "general";
        }
        StringBuilder sb = new StringBuilder(topic.length());
        for (int i = 0; i < topic.length(); i++) {
            char c = topic.charAt(i);
            if (c == '\r' || c == '\n' || c == '\0') {
                sb.append('_');
            } else {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private record QueryOptions(Set<String> topics, boolean hasSince, long sinceSeq) {
    }

    private final class ClientSession implements AutoCloseable {
        private final long id;
        private final HttpExchange exchange;
        private final Set<String> topics;
        private final boolean hasSince;
        private final long sinceSeq;
        private final int maxQueue;

        private final ArrayDeque<MindEvent> queue;
        private final ReentrantLock lock = new ReentrantLock();
        private final Condition notEmpty = lock.newCondition();
        private final AtomicBoolean closed = new AtomicBoolean(false);
        private final AtomicLong dropped = new AtomicLong(0L);

        private volatile AutoCloseable subscription;
        private volatile OutputStream out;
        private Thread worker;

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
            this.queue = new ArrayDeque<>(Math.min(maxQueue, 64));
        }

        void start() {
            if (closed.get()) {
                return;
            }
            this.worker = Thread.ofVirtual()
                    .name("oalgomind-sse-client-" + id)
                    .start(this::streamLoop);
        }

        private void enqueue(MindEvent event) {
            if (closed.get()) {
                return;
            }
            lock.lock();
            try {
                if (closed.get()) {
                    return;
                }
                while (queue.size() >= maxQueue) {
                    queue.pollFirst();
                    dropped.incrementAndGet();
                    totalDropped.incrementAndGet();
                }
                queue.addLast(event);
                notEmpty.signal();
            } finally {
                lock.unlock();
            }
        }

        private void streamLoop() {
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
                    for (MindEvent ev : replay) {
                        if (closed.get()) {
                            return;
                        }
                        if (ev.seq() <= lastSentSeq) {
                            continue;
                        }
                        os.write(formatSseFrame(ev));
                        lastSentSeq = ev.seq();
                        totalSent.incrementAndGet();
                    }
                    os.flush();
                }

                long nextKeepAliveNs = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(keepAliveMs);
                while (!closed.get() && !SseStreamHandler.this.closed.get()) {
                    MindEvent next = null;
                    boolean sendKeepAlive = false;

                    lock.lock();
                    try {
                        while (queue.isEmpty() && !closed.get() && !SseStreamHandler.this.closed.get()) {
                            long remainingNs = nextKeepAliveNs - System.nanoTime();
                            if (remainingNs <= 0L) {
                                sendKeepAlive = true;
                                break;
                            }
                            notEmpty.awaitNanos(remainingNs);
                        }
                        if (closed.get() || SseStreamHandler.this.closed.get()) {
                            return;
                        }
                        if (!queue.isEmpty()) {
                            next = queue.pollFirst();
                        }
                    } finally {
                        lock.unlock();
                    }

                    if (next != null) {
                        if (next.seq() <= lastSentSeq) {
                            continue;
                        }
                        os.write(formatSseFrame(next));
                        os.flush();
                        lastSentSeq = next.seq();
                        totalSent.incrementAndGet();
                        nextKeepAliveNs = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(keepAliveMs);
                    } else if (sendKeepAlive) {
                        os.write(KEEPALIVE_FRAME);
                        os.flush();
                        nextKeepAliveNs = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(keepAliveMs);
                    }
                }
            } catch (IOException ignored) {
                // Normal client disconnect / broken pipe.
            } catch (InterruptedException ignored) {
                Thread.currentThread().interrupt();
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

            lock.lock();
            try {
                queue.clear();
                notEmpty.signalAll();
            } finally {
                lock.unlock();
            }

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
