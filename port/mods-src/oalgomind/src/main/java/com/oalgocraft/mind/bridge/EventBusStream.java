package com.oalgocraft.mind.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.MindEventSink;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.Condition;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Thread-safe, non-blocking real-time event bus with a bounded ring buffer and
 * asynchronous per-subscriber virtual-thread fanout.
 *
 * <p>Slow or blocked subscribers never stall publishers (such as the Minecraft tick
 * thread) or other subscribers: each subscription owns a bounded FIFO queue that
 * drops its oldest item when full.
 */
public final class EventBusStream implements MindEventSink, AutoCloseable {
    public static final int DEFAULT_CAPACITY = 8192;
    public static final int DEFAULT_SUBSCRIBER_QUEUE_CAPACITY = 1024;
    private static final int DEFAULT_RECENT_LIMIT = 200;
    private static final int MAX_TRACKED_TOPICS = 256;
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.sse");

    private final int capacity;
    private final int subscriberQueueCapacity;
    private final MindEvent[] ring;
    private final ReentrantLock ringLock = new ReentrantLock();
    private int head;
    private int size;

    private final AtomicLong seqGen = new AtomicLong(0L);
    private final AtomicLong totalPublished = new AtomicLong(0L);
    private final AtomicLong totalEvicted = new AtomicLong(0L);
    private final AtomicLong totalSubscriberDrops = new AtomicLong(0L);
    private final AtomicLong subscriberIdGen = new AtomicLong(0L);
    private final AtomicBoolean closed = new AtomicBoolean(false);

    private final ConcurrentHashMap<String, AtomicLong> topicCounts = new ConcurrentHashMap<>();
    private final CopyOnWriteArrayList<Subscription> subscribers = new CopyOnWriteArrayList<>();

    public EventBusStream() {
        this(DEFAULT_CAPACITY, DEFAULT_SUBSCRIBER_QUEUE_CAPACITY, MindContext.get());
    }

    public EventBusStream(int capacity) {
        this(capacity, DEFAULT_SUBSCRIBER_QUEUE_CAPACITY, MindContext.get());
    }

    public EventBusStream(int capacity, int subscriberQueueCapacity, boolean autoRegister) {
        this(capacity, subscriberQueueCapacity, autoRegister ? MindContext.get() : null);
    }

    public EventBusStream(int capacity, int subscriberQueueCapacity, MindContext context) {
        if (capacity < 1) {
            throw new IllegalArgumentException("capacity must be >= 1, got " + capacity);
        }
        if (subscriberQueueCapacity < 1) {
            throw new IllegalArgumentException(
                    "subscriberQueueCapacity must be >= 1, got " + subscriberQueueCapacity);
        }
        this.capacity = capacity;
        this.subscriberQueueCapacity = subscriberQueueCapacity;
        this.ring = new MindEvent[capacity];
        if (context != null) {
            register(context);
        }
    }

    /**
     * Registers this event bus as the active event sink, service, and RPC provider
     * for {@code events.recent} and {@code events.stats}.
     */
    public void register() {
        register(MindContext.get());
    }

    public void register(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.setEventSink(this);
        ctx.registerService(EventBusStream.class, this);
        ctx.registerRpc("events.recent", this::handleRecentRpc);
        ctx.registerRpc("events.stats", this::handleStatsRpc);
    }

    @Override
    public void publish(String topic, String severity, JsonObject data) {
        publishInternal(topic, severity, data, true);
    }

    /**
     * Publishes a freshly constructed, caller-owned payload without taking a defensive
     * {@link JsonObject#deepCopy()}. Callers MUST NOT mutate {@code ownedData} after publishing.
     */
    public void publishOwned(String topic, String severity, JsonObject ownedData) {
        publishInternal(topic, severity, ownedData, false);
    }

    private void publishInternal(String topic, String severity, JsonObject data, boolean copyPayload) {
        if (closed.get()) {
            return;
        }
        String normTopic = (topic == null || topic.isBlank()) ? "general" : topic.trim();
        String normSeverity = (severity == null || severity.isBlank())
                ? "INFO"
                : severity.trim().toUpperCase(Locale.ROOT);
        JsonObject payload = data == null ? new JsonObject() : (copyPayload ? data.deepCopy() : data);
        long now = System.currentTimeMillis();

        MindEvent event;
        ringLock.lock();
        try {
            if (closed.get()) {
                return;
            }
            long seq = seqGen.incrementAndGet();
            event = new MindEvent(seq, now, normTopic, normSeverity, payload);
            if (size == capacity) {
                ring[head] = event;
                head = (head + 1) % capacity;
                totalEvicted.incrementAndGet();
            } else {
                int idx = (head + size) % capacity;
                ring[idx] = event;
                size++;
            }
        } finally {
            ringLock.unlock();
        }

        totalPublished.incrementAndGet();
        incrementTopicCounter(normTopic);

        if (subscribers.isEmpty()) {
            return;
        }
        // Non-blocking fanout: each subscription merely enqueues with drop-oldest.
        for (Subscription sub : subscribers) {
            sub.offer(event);
        }
    }

    /**
     * Returns buffered events strictly newer than {@code sinceSeq} in ascending sequence order.
     *
     * <p>When {@code sinceSeq > 0}, returns the oldest matching events after {@code sinceSeq}
     * (gap-free forward cursor replay). When {@code sinceSeq <= 0}, returns the newest matching
     * events up to {@code limit} (still sorted in ascending sequence order).
     */
    public List<MindEvent> recent(long sinceSeq, Set<String> topics, int limit) {
        int effectiveLimit = limit <= 0 ? DEFAULT_RECENT_LIMIT : Math.min(limit, capacity);
        Set<String> normalizedFilter = normalizeTopics(topics);

        ringLock.lock();
        try {
            if (size == 0) {
                return List.of();
            }
            if (sinceSeq > 0) {
                List<MindEvent> out = new ArrayList<>(Math.min(effectiveLimit, size));
                for (int i = 0; i < size; i++) {
                    MindEvent ev = ring[(head + i) % capacity];
                    if (ev == null || ev.seq() <= sinceSeq) {
                        continue;
                    }
                    if (!matchesTopic(ev.topic(), normalizedFilter)) {
                        continue;
                    }
                    out.add(ev);
                    if (out.size() >= effectiveLimit) {
                        break;
                    }
                }
                return out;
            }

            ArrayDeque<MindEvent> tail = new ArrayDeque<>(Math.min(effectiveLimit, size));
            for (int i = size - 1; i >= 0; i--) {
                MindEvent ev = ring[(head + i) % capacity];
                if (ev == null) {
                    continue;
                }
                if (!matchesTopic(ev.topic(), normalizedFilter)) {
                    continue;
                }
                tail.addFirst(ev);
                if (tail.size() >= effectiveLimit) {
                    break;
                }
            }
            return new ArrayList<>(tail);
        } finally {
            ringLock.unlock();
        }
    }

    /**
     * Subscribes to all future events asynchronously. Calling {@code close()} on the
     * returned handle unsubscribes and stops the subscriber's virtual thread.
     */
    public AutoCloseable subscribe(Consumer<MindEvent> listener) {
        return subscribe(null, listener);
    }

    /**
     * Subscribes asynchronously to future events matching {@code topics} (empty/null/"*" = all).
     */
    public AutoCloseable subscribe(Set<String> topics, Consumer<MindEvent> listener) {
        return subscribe(topics, subscriberQueueCapacity, listener);
    }

    /**
     * Subscribes asynchronously with an explicit per-subscriber bounded queue capacity.
     */
    public AutoCloseable subscribe(Set<String> topics, int queueCapacity, Consumer<MindEvent> listener) {
        if (listener == null) {
            throw new IllegalArgumentException("listener must not be null");
        }
        if (queueCapacity < 1) {
            throw new IllegalArgumentException("queueCapacity must be >= 1, got " + queueCapacity);
        }
        if (closed.get()) {
            return () -> { };
        }
        long id = subscriberIdGen.incrementAndGet();
        Set<String> normalized = normalizeTopics(topics);
        final Subscription[] holder = new Subscription[1];
        Subscription sub = new Subscription(
                id,
                normalized,
                queueCapacity,
                listener,
                totalSubscriberDrops,
                () -> {
                    Subscription s = holder[0];
                    if (s != null) {
                        subscribers.remove(s);
                    }
                }
        );
        holder[0] = sub;
        subscribers.add(sub);
        if (closed.get()) {
            sub.close();
            return () -> { };
        }
        sub.start();
        return sub;
    }

    public long latestSeq() {
        return seqGen.get();
    }

    public long oldestSeq() {
        ringLock.lock();
        try {
            if (size == 0 || ring[head] == null) {
                return 0L;
            }
            return ring[head].seq();
        } finally {
            ringLock.unlock();
        }
    }

    public int size() {
        ringLock.lock();
        try {
            return size;
        } finally {
            ringLock.unlock();
        }
    }

    public int capacity() {
        return capacity;
    }

    public int subscriberCount() {
        return subscribers.size();
    }

    public long totalPublished() {
        return totalPublished.get();
    }

    public long totalEvicted() {
        return totalEvicted.get();
    }

    public long totalSubscriberDrops() {
        return totalSubscriberDrops.get();
    }

    public boolean isClosed() {
        return closed.get();
    }

    /**
     * Clears buffered events without resetting the monotonic sequence counter.
     */
    public void clear() {
        ringLock.lock();
        try {
            for (int i = 0; i < capacity; i++) {
                ring[i] = null;
            }
            head = 0;
            size = 0;
        } finally {
            ringLock.unlock();
        }
    }

    public JsonObject stats() {
        JsonObject o = JsonUtil.ok();
        o.addProperty("latestSeq", latestSeq());
        o.addProperty("oldestSeq", oldestSeq());
        o.addProperty("buffered", size());
        o.addProperty("capacity", capacity);
        o.addProperty("totalPublished", totalPublished.get());
        o.addProperty("evicted", totalEvicted.get());
        o.addProperty("totalSubscriberDrops", totalSubscriberDrops.get());
        o.addProperty("subscribers", subscribers.size());
        o.addProperty("closed", closed.get());

        JsonObject topicsObj = new JsonObject();
        TreeMap<String, Long> sorted = new TreeMap<>();
        for (Map.Entry<String, AtomicLong> e : topicCounts.entrySet()) {
            sorted.put(e.getKey(), e.getValue().get());
        }
        for (Map.Entry<String, Long> e : sorted.entrySet()) {
            topicsObj.addProperty(e.getKey(), e.getValue());
        }
        o.add("topics", topicsObj);
        return o;
    }

    @Override
    public void close() {
        if (!closed.compareAndSet(false, true)) {
            return;
        }
        List<Subscription> snapshot = new ArrayList<>(subscribers);
        subscribers.clear();
        for (Subscription sub : snapshot) {
            sub.close();
        }
        clear();
    }

    private JsonObject handleRecentRpc(JsonObject params) {
        long since = JsonUtil.getLong(params, "since",
                JsonUtil.getLong(params, "sinceSeq",
                        JsonUtil.getLong(params, "after", 0L)));
        int limit = JsonUtil.getInt(params, "limit", DEFAULT_RECENT_LIMIT);
        Set<String> topics = extractTopics(params);

        List<MindEvent> events = recent(since, topics, limit);
        long latest = latestSeq();
        long oldest = oldestSeq();
        boolean truncated = false;
        if (since > 0 && !events.isEmpty() && events.size() == Math.min(limit <= 0 ? DEFAULT_RECENT_LIMIT : limit, capacity)) {
            long lastReturned = events.get(events.size() - 1).seq();
            truncated = lastReturned < latest && !recent(lastReturned, topics, 1).isEmpty();
        }

        JsonArray arr = new JsonArray(events.size());
        for (MindEvent ev : events) {
            arr.add(ev.toJson());
        }

        JsonObject o = JsonUtil.ok();
        o.add("events", arr);
        o.addProperty("count", events.size());
        o.addProperty("since", since);
        o.addProperty("latestSeq", latest);
        o.addProperty("oldestSeq", oldest);
        o.addProperty("truncated", truncated);
        return o;
    }

    private JsonObject handleStatsRpc(JsonObject params) {
        return stats();
    }

    private void incrementTopicCounter(String topic) {
        AtomicLong counter = topicCounts.get(topic);
        if (counter != null) {
            counter.incrementAndGet();
            return;
        }
        String key = topic.toLowerCase(Locale.ROOT);
        counter = topicCounts.get(key);
        if (counter != null) {
            counter.incrementAndGet();
            return;
        }
        if (topicCounts.size() >= MAX_TRACKED_TOPICS) {
            topicCounts.computeIfAbsent("_other", k -> new AtomicLong()).incrementAndGet();
            return;
        }
        topicCounts.computeIfAbsent(key, k -> new AtomicLong()).incrementAndGet();
    }

    public static Set<String> parseTopics(String csv) {
        if (csv == null || csv.isBlank()) {
            return Collections.emptySet();
        }
        Set<String> out = new LinkedHashSet<>();
        for (String part : csv.split(",")) {
            String trimmed = part.trim().toLowerCase(Locale.ROOT);
            if (trimmed.isEmpty()) {
                continue;
            }
            if ("*".equals(trimmed) || "all".equals(trimmed)) {
                return Collections.emptySet();
            }
            out.add(trimmed);
        }
        return out.isEmpty() ? Collections.emptySet() : Collections.unmodifiableSet(out);
    }

    public static Set<String> extractTopics(JsonObject params) {
        if (params == null) {
            return Collections.emptySet();
        }
        if (params.has("topics") && !params.get("topics").isJsonNull()) {
            JsonElement el = params.get("topics");
            if (el.isJsonPrimitive()) {
                return parseTopics(el.getAsString());
            }
            if (el.isJsonArray()) {
                Set<String> out = new LinkedHashSet<>();
                for (JsonElement item : el.getAsJsonArray()) {
                    if (item != null && item.isJsonPrimitive()) {
                        String trimmed = item.getAsString().trim().toLowerCase(Locale.ROOT);
                        if (trimmed.isEmpty()) {
                            continue;
                        }
                        if ("*".equals(trimmed) || "all".equals(trimmed)) {
                            return Collections.emptySet();
                        }
                        out.add(trimmed);
                    }
                }
                return out.isEmpty() ? Collections.emptySet() : Collections.unmodifiableSet(out);
            }
        }
        String single = JsonUtil.getString(params, "topic", null);
        return parseTopics(single);
    }

    public static Set<String> normalizeTopics(Set<String> raw) {
        if (raw == null || raw.isEmpty()) {
            return Collections.emptySet();
        }
        Set<String> out = new LinkedHashSet<>();
        for (String t : raw) {
            if (t == null) {
                continue;
            }
            String trimmed = t.trim().toLowerCase(Locale.ROOT);
            if (trimmed.isEmpty()) {
                continue;
            }
            if ("*".equals(trimmed) || "all".equals(trimmed)) {
                return Collections.emptySet();
            }
            out.add(trimmed);
        }
        return out.isEmpty() ? Collections.emptySet() : Collections.unmodifiableSet(out);
    }

    public static boolean matchesTopic(String topic, Set<String> normalizedFilter) {
        if (normalizedFilter == null || normalizedFilter.isEmpty()) {
            return true;
        }
        if (topic == null) {
            return false;
        }
        return normalizedFilter.contains(topic.toLowerCase(Locale.ROOT));
    }

    private static final class Subscription implements AutoCloseable {
        private final long id;
        private final Set<String> topics;
        private final int maxQueue;
        private final Consumer<MindEvent> listener;
        private final AtomicLong totalDropped;
        private final Runnable onClose;

        private final ArrayDeque<MindEvent> queue;
        private final ReentrantLock lock = new ReentrantLock();
        private final Condition notEmpty = lock.newCondition();
        private final AtomicBoolean closed = new AtomicBoolean(false);
        private final AtomicLong dropped = new AtomicLong(0L);
        private final AtomicLong delivered = new AtomicLong(0L);
        private Thread worker;

        Subscription(
                long id,
                Set<String> topics,
                int maxQueue,
                Consumer<MindEvent> listener,
                AtomicLong totalDropped,
                Runnable onClose
        ) {
            this.id = id;
            this.topics = topics;
            this.maxQueue = maxQueue;
            this.listener = listener;
            this.totalDropped = totalDropped;
            this.onClose = onClose;
            this.queue = new ArrayDeque<>(Math.min(maxQueue, 64));
        }

        void start() {
            this.worker = Thread.ofVirtual()
                    .name("oalgomind-event-sub-" + id)
                    .start(this::runLoop);
        }

        void offer(MindEvent event) {
            if (closed.get() || !matchesTopic(event.topic(), topics)) {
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

        private void runLoop() {
            try {
                while (!closed.get()) {
                    MindEvent ev;
                    lock.lock();
                    try {
                        while (queue.isEmpty() && !closed.get()) {
                            notEmpty.await();
                        }
                        if (closed.get()) {
                            return;
                        }
                        ev = queue.pollFirst();
                    } finally {
                        lock.unlock();
                    }
                    if (ev == null) {
                        continue;
                    }
                    try {
                        listener.accept(ev);
                        delivered.incrementAndGet();
                    } catch (Throwable t) {
                        if (!closed.get()) {
                            LOG.warn("[oalgomind.sse] Event subscriber {} threw: {}", id, t.toString());
                        }
                    }
                }
            } catch (InterruptedException ignored) {
                Thread.currentThread().interrupt();
            } finally {
                close();
            }
        }

        @Override
        public void close() {
            if (!closed.compareAndSet(false, true)) {
                return;
            }
            onClose.run();
            lock.lock();
            try {
                queue.clear();
                notEmpty.signalAll();
            } finally {
                lock.unlock();
            }
            Thread t = this.worker;
            if (t != null && t != Thread.currentThread()) {
                t.interrupt();
            }
        }
    }
}
