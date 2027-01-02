package com.oalgocraft.mind.bridge;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.MindEventSink;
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
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.concurrent.atomic.LongAdder;
import java.util.concurrent.locks.LockSupport;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Thread-safe, non-blocking real-time event bus with a lock-free-read sequence-indexed ring buffer
 * and asynchronous per-subscriber virtual-thread fanout backed by bounded drop-oldest ring buffers.
 *
 * <p>Slow or blocked subscribers never stall publishers (such as the Minecraft tick
 * thread) or other subscribers: each subscription owns a bounded circular ring buffer that
 * drops its oldest item when full, uses lock-free {@link LockSupport} signaling (zero wakeup
 * overhead during bursts), and drains in batches.
 */
public final class EventBusStream implements MindEventSink, AutoCloseable {
    public static final int DEFAULT_CAPACITY = 8192;
    public static final int DEFAULT_SUBSCRIBER_QUEUE_CAPACITY = 1024;
    private static final int DEFAULT_RECENT_LIMIT = 200;
    private static final int MAX_TRACKED_TOPICS = 256;
    private static final int SUBSCRIBER_DRAIN_BATCH = 64;
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.sse");

    private final int capacity;
    private final int subscriberQueueCapacity;
    private final int ringMask;
    private final AtomicReferenceArray<MindEvent> ring;
    private final ReentrantLock writeLock = new ReentrantLock();

    private volatile long publishedSeq = 0L;
    private volatile long clearFloorSeq = 0L;

    private final LongAdder totalPublished = new LongAdder();
    private final LongAdder totalEvicted = new LongAdder();
    private final LongAdder totalSubscriberDrops = new LongAdder();
    private final AtomicLong subscriberIdGen = new AtomicLong(0L);
    private final AtomicBoolean closed = new AtomicBoolean(false);

    private final ConcurrentHashMap<String, LongAdder> topicCounts = new ConcurrentHashMap<>();
    private final CopyOnWriteArrayList<Subscription> subscribers = new CopyOnWriteArrayList<>();
    private static final Subscription[] EMPTY_SUBS = new Subscription[0];
    private final Object subMutationLock = new Object();
    private volatile Subscription[] subscriberArray = EMPTY_SUBS;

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
        int ringLen = nextPowerOfTwo(capacity);
        this.ringMask = ringLen - 1;
        this.ring = new AtomicReferenceArray<>(ringLen);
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
        String normTopic = normalizeTopicFast(topic);
        String normSeverity = normalizeSeverityFast(severity);
        JsonObject payload = data == null ? new JsonObject() : (copyPayload ? data.deepCopy() : data);
        long now = System.currentTimeMillis();

        MindEvent event;
        boolean evicted;
        Subscription[] subsSnapshot;
        long wakeMask = 0L;
        List<Subscription> extraWake = null;
        writeLock.lock();
        try {
            if (closed.get()) {
                return;
            }
            long prev = publishedSeq;
            long seq = prev + 1L;
            evicted = (prev - clearFloorSeq) >= capacity;
            event = new MindEvent(seq, now, normTopic, normSeverity, payload);
            ring.setRelease((int) (seq & ringMask), event);
            publishedSeq = seq;
            subsSnapshot = subscriberArray;
            // Enqueue to subscribers under writeLock (pure in-memory O(1) drop-oldest ring write,
            // never blocking or invoking callbacks) so multi-producer fanout preserves strict
            // ascending sequence order. Wakeups are deferred until after writeLock.unlock().
            for (int i = 0; i < subsSnapshot.length; i++) {
                Subscription sub = subsSnapshot[i];
                if (sub.offerDeferredWake(event)) {
                    if (i < 64) {
                        wakeMask |= (1L << i);
                    } else {
                        if (extraWake == null) {
                            extraWake = new ArrayList<>(4);
                        }
                        extraWake.add(sub);
                    }
                }
            }
        } finally {
            writeLock.unlock();
        }

        if (wakeMask != 0L) {
            while (wakeMask != 0L) {
                int idx = Long.numberOfTrailingZeros(wakeMask);
                wakeMask &= (wakeMask - 1L);
                subsSnapshot[idx].wakeIfParked();
            }
        }
        if (extraWake != null) {
            for (int i = 0; i < extraWake.size(); i++) {
                extraWake.get(i).wakeIfParked();
            }
        }

        if (evicted) {
            totalEvicted.increment();
        }
        totalPublished.increment();
        incrementTopicCounter(normTopic);
    }

    /**
     * Returns buffered events strictly newer than {@code sinceSeq} in ascending sequence order.
     *
     * <p>Completely lock-free using sequence-indexed addressing (O(1) direct jump for
     * {@code sinceSeq > 0}). When {@code sinceSeq > 0}, returns the oldest matching events after
     * {@code sinceSeq} (gap-free forward cursor replay). When {@code sinceSeq <= 0}, returns the
     * newest matching events up to {@code limit} (still sorted in ascending sequence order).
     */
    public List<MindEvent> recent(long sinceSeq, Set<String> topics, int limit) {
        int effectiveLimit = limit <= 0 ? DEFAULT_RECENT_LIMIT : Math.min(limit, capacity);
        long hi = publishedSeq;
        long floor = clearFloorSeq;
        if (hi <= floor) {
            return List.of();
        }
        long lo = Math.max(floor + 1L, hi - capacity + 1L);
        Set<String> normalizedFilter = normalizeTopics(topics);

        if (sinceSeq > 0L) {
            long start = Math.max(lo, sinceSeq + 1L);
            if (start > hi) {
                return List.of();
            }
            int est = (int) Math.min(effectiveLimit, hi - start + 1L);
            List<MindEvent> out = new ArrayList<>(est);
            int mask = ringMask;
            for (long s = start; s <= hi; s++) {
                MindEvent ev = ring.getAcquire((int) (s & mask));
                if (ev == null || ev.seq() != s) {
                    continue;
                }
                if (s <= clearFloorSeq) {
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

        int est = (int) Math.min(effectiveLimit, hi - lo + 1L);
        ArrayList<MindEvent> reversed = new ArrayList<>(est);
        int mask = ringMask;
        for (long s = hi; s >= lo; s--) {
            MindEvent ev = ring.getAcquire((int) (s & mask));
            if (ev == null || ev.seq() != s) {
                break;
            }
            if (s <= clearFloorSeq) {
                break;
            }
            if (!matchesTopic(ev.topic(), normalizedFilter)) {
                continue;
            }
            reversed.add(ev);
            if (reversed.size() >= effectiveLimit) {
                break;
            }
        }
        if (reversed.size() > 1) {
            Collections.reverse(reversed);
        }
        return reversed;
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
                        synchronized (subMutationLock) {
                            subscribers.remove(s);
                            refreshSubscriberArrayLocked();
                        }
                    }
                }
        );
        holder[0] = sub;
        synchronized (subMutationLock) {
            subscribers.add(sub);
            refreshSubscriberArrayLocked();
        }
        if (closed.get()) {
            sub.close();
            return () -> { };
        }
        sub.start();
        return sub;
    }

    private void refreshSubscriberArrayLocked() {
        Subscription[] arr = subscribers.toArray(EMPTY_SUBS);
        subscriberArray = arr.length == 0 ? EMPTY_SUBS : arr;
    }

    public long latestSeq() {
        return publishedSeq;
    }

    public long oldestSeq() {
        long hi = publishedSeq;
        long floor = clearFloorSeq;
        if (hi <= floor) {
            return 0L;
        }
        return Math.max(floor + 1L, hi - capacity + 1L);
    }

    public int size() {
        long hi = publishedSeq;
        long floor = clearFloorSeq;
        long count = hi - floor;
        if (count <= 0L) {
            return 0;
        }
        return (int) Math.min(capacity, count);
    }

    public int capacity() {
        return capacity;
    }

    public int subscriberCount() {
        return subscribers.size();
    }

    public long totalPublished() {
        return totalPublished.sum();
    }

    public long totalEvicted() {
        return totalEvicted.sum();
    }

    public long totalSubscriberDrops() {
        return totalSubscriberDrops.sum();
    }

    public boolean isClosed() {
        return closed.get();
    }

    /**
     * Clears buffered events without resetting the monotonic sequence counter.
     */
    public void clear() {
        writeLock.lock();
        try {
            clearFloorSeq = publishedSeq;
            int len = ring.length();
            for (int i = 0; i < len; i++) {
                ring.setRelease(i, null);
            }
        } finally {
            writeLock.unlock();
        }
    }

    public JsonObject stats() {
        long hi = publishedSeq;
        long floor = clearFloorSeq;
        int buffered = hi <= floor ? 0 : (int) Math.min(capacity, hi - floor);
        long oldest = hi <= floor ? 0L : Math.max(floor + 1L, hi - capacity + 1L);

        JsonObject o = JsonUtil.ok();
        o.addProperty("latestSeq", hi);
        o.addProperty("oldestSeq", oldest);
        o.addProperty("buffered", buffered);
        o.addProperty("capacity", capacity);
        o.addProperty("totalPublished", totalPublished.sum());
        o.addProperty("evicted", totalEvicted.sum());
        o.addProperty("totalSubscriberDrops", totalSubscriberDrops.sum());
        o.addProperty("subscribers", subscribers.size());
        o.addProperty("closed", closed.get());

        JsonObject topicsObj = new JsonObject();
        TreeMap<String, Long> sorted = new TreeMap<>();
        for (Map.Entry<String, LongAdder> e : topicCounts.entrySet()) {
            sorted.put(e.getKey(), e.getValue().sum());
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
        List<Subscription> snapshot;
        synchronized (subMutationLock) {
            snapshot = new ArrayList<>(subscribers);
            subscribers.clear();
            subscriberArray = EMPTY_SUBS;
        }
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
        int effLimit = Math.min(limit <= 0 ? DEFAULT_RECENT_LIMIT : limit, capacity);
        if (since > 0L && !events.isEmpty() && events.size() == effLimit) {
            long lastReturned = events.get(events.size() - 1).seq();
            truncated = lastReturned < latest && !recent(lastReturned, topics, 1).isEmpty();
        }

        JsonArray arr = new JsonArray(events.size());
        for (int i = 0; i < events.size(); i++) {
            arr.add(events.get(i).toJson());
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
        LongAdder counter = topicCounts.get(topic);
        if (counter != null) {
            counter.increment();
            return;
        }
        String key = hasUpperCase(topic) ? topic.toLowerCase(Locale.ROOT) : topic;
        counter = topicCounts.get(key);
        if (counter != null) {
            counter.increment();
            return;
        }
        if (topicCounts.size() >= MAX_TRACKED_TOPICS) {
            topicCounts.computeIfAbsent("_other", k -> new LongAdder()).increment();
            return;
        }
        topicCounts.computeIfAbsent(key, k -> new LongAdder()).increment();
    }

    private static String normalizeTopicFast(String topic) {
        if (topic == null || topic.isEmpty()) {
            return "general";
        }
        int len = topic.length();
        if (topic.charAt(0) > ' ' && topic.charAt(len - 1) > ' ') {
            return topic;
        }
        String trimmed = topic.trim();
        return trimmed.isEmpty() ? "general" : trimmed;
    }

    private static String normalizeSeverityFast(String severity) {
        if (severity == null || severity.isEmpty()) {
            return "INFO";
        }
        if ("INFO".equals(severity) || "WARN".equals(severity) || "ERROR".equals(severity)
                || "DEBUG".equals(severity) || "FATAL".equals(severity)) {
            return severity;
        }
        String trimmed = severity.trim();
        return trimmed.isEmpty() ? "INFO" : trimmed.toUpperCase(Locale.ROOT);
    }

    private static boolean hasUpperCase(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                return true;
            }
            if (c >= 0x80 && Character.isUpperCase(c)) {
                return true;
            }
        }
        return false;
    }

    static int nextPowerOfTwo(int value) {
        if (value <= 1) {
            return 1;
        }
        int highest = Integer.highestOneBit(value - 1);
        int next = highest << 1;
        return next > 0 ? next : (1 << 30);
    }

    public static Set<String> parseTopics(String csv) {
        if (csv == null || csv.isBlank()) {
            return Collections.emptySet();
        }
        Set<String> out = new LinkedHashSet<>();
        int len = csv.length();
        int start = 0;
        while (start <= len) {
            int comma = csv.indexOf(',', start);
            int end = comma < 0 ? len : comma;
            int s = start;
            int e = end;
            while (s < e && csv.charAt(s) <= ' ') {
                s++;
            }
            while (e > s && csv.charAt(e - 1) <= ' ') {
                e--;
            }
            if (s < e) {
                String part = csv.substring(s, e);
                String norm = hasUpperCase(part) ? part.toLowerCase(Locale.ROOT) : part;
                if ("*".equals(norm) || "all".equals(norm)) {
                    return Collections.emptySet();
                }
                out.add(norm);
            }
            if (comma < 0) {
                break;
            }
            start = comma + 1;
        }
        return out.isEmpty() ? Collections.emptySet() : Collections.unmodifiableSet(out);
    }

    public static Set<String> extractTopics(JsonObject params) {
        if (params == null) {
            return Collections.emptySet();
        }
        JsonElement el = params.get("topics");
        if (el != null && !el.isJsonNull()) {
            if (el.isJsonPrimitive()) {
                return parseTopics(el.getAsString());
            }
            if (el.isJsonArray()) {
                JsonArray arr = el.getAsJsonArray();
                Set<String> out = new LinkedHashSet<>(arr.size());
                for (int i = 0; i < arr.size(); i++) {
                    JsonElement item = arr.get(i);
                    if (item != null && item.isJsonPrimitive()) {
                        String trimmed = item.getAsString().trim();
                        if (trimmed.isEmpty()) {
                            continue;
                        }
                        String norm = hasUpperCase(trimmed) ? trimmed.toLowerCase(Locale.ROOT) : trimmed;
                        if ("*".equals(norm) || "all".equals(norm)) {
                            return Collections.emptySet();
                        }
                        out.add(norm);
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
        // Fast check if already clean lowercase without wildcards.
        boolean needsCopy = false;
        for (String t : raw) {
            if (t == null || t.isEmpty() || t.charAt(0) <= ' ' || t.charAt(t.length() - 1) <= ' '
                    || hasUpperCase(t) || "*".equals(t) || "all".equals(t)) {
                needsCopy = true;
                break;
            }
        }
        if (!needsCopy) {
            return raw;
        }
        Set<String> out = new LinkedHashSet<>(raw.size());
        for (String t : raw) {
            if (t == null) {
                continue;
            }
            String trimmed = t.trim();
            if (trimmed.isEmpty()) {
                continue;
            }
            String norm = hasUpperCase(trimmed) ? trimmed.toLowerCase(Locale.ROOT) : trimmed;
            if ("*".equals(norm) || "all".equals(norm)) {
                return Collections.emptySet();
            }
            out.add(norm);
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
        if (normalizedFilter.contains(topic)) {
            return true;
        }
        return hasUpperCase(topic) && normalizedFilter.contains(topic.toLowerCase(Locale.ROOT));
    }

    /**
     * Shared bounded circular drop-oldest ring buffer with batch draining and lock-free
     * {@link LockSupport} wakeup signaling (zero condition-queue traffic during bursts).
     */
    static final class BoundedDropOldestRing<T> {
        private static final int STATE_RUNNING = 0;
        private static final int STATE_PARKED = 1;
        private static final int STATE_CLOSED = 2;

        private final Object[] ring;
        private final int mask;
        private final int capacity;
        private final ReentrantLock lock = new ReentrantLock();
        private final AtomicInteger consumerState = new AtomicInteger(STATE_RUNNING);
        private final LongAdder dropped = new LongAdder();
        private final LongAdder sharedDropped;

        private int head;
        private int size;
        private volatile int approxSize;
        private volatile Thread consumerThread;

        BoundedDropOldestRing(int capacity, LongAdder sharedDropped) {
            if (capacity < 1) {
                throw new IllegalArgumentException("capacity must be >= 1, got " + capacity);
            }
            this.capacity = capacity;
            int backingLen = nextPowerOfTwo(capacity);
            this.ring = new Object[backingLen];
            this.mask = backingLen - 1;
            this.sharedDropped = sharedDropped;
        }

        void bindConsumerThread(Thread t) {
            this.consumerThread = t;
        }

        boolean offer(T item) {
            if (!offerNoWake(item)) {
                return false;
            }
            wakeConsumerIfParked();
            return true;
        }

        boolean offerNoWake(T item) {
            if (item == null || consumerState.get() == STATE_CLOSED) {
                return false;
            }
            boolean evicted = false;
            lock.lock();
            try {
                if (consumerState.get() == STATE_CLOSED) {
                    return false;
                }
                if (size == capacity) {
                    ring[head] = null;
                    head = (head + 1) & mask;
                    size--;
                    evicted = true;
                }
                ring[(head + size) & mask] = item;
                size++;
                approxSize = size;
            } finally {
                lock.unlock();
            }
            if (evicted) {
                dropped.increment();
                if (sharedDropped != null) {
                    sharedDropped.increment();
                }
            }
            return true;
        }

        void wakeConsumerIfParked() {
            if (consumerState.get() == STATE_PARKED
                    && consumerState.compareAndSet(STATE_PARKED, STATE_RUNNING)) {
                Thread t = consumerThread;
                if (t != null) {
                    LockSupport.unpark(t);
                }
            }
        }

        int drainInto(Object[] dst) {
            if (approxSize == 0) {
                return 0;
            }
            lock.lock();
            try {
                int n = Math.min(size, dst.length);
                if (n == 0) {
                    return 0;
                }
                int h = head;
                int m = mask;
                for (int i = 0; i < n; i++) {
                    int idx = (h + i) & m;
                    dst[i] = ring[idx];
                    ring[idx] = null;
                }
                head = (h + n) & m;
                size -= n;
                approxSize = size;
                return n;
            } finally {
                lock.unlock();
            }
        }

        void parkUntilAvailable() {
            parkUntilAvailableNanos(-1L);
        }

        void parkUntilAvailableNanos(long timeoutNanos) {
            if (approxSize > 0 || consumerState.get() == STATE_CLOSED) {
                return;
            }
            consumerThread = Thread.currentThread();
            if (!consumerState.compareAndSet(STATE_RUNNING, STATE_PARKED)) {
                return;
            }
            // Store-load barrier: re-check approxSize after advertising STATE_PARKED.
            if (approxSize > 0) {
                consumerState.compareAndSet(STATE_PARKED, STATE_RUNNING);
                return;
            }
            if (timeoutNanos < 0L) {
                LockSupport.park(this);
            } else if (timeoutNanos > 0L) {
                LockSupport.parkNanos(this, timeoutNanos);
            }
            consumerState.compareAndSet(STATE_PARKED, STATE_RUNNING);
        }

        void clear() {
            lock.lock();
            try {
                int h = head;
                int m = mask;
                for (int i = 0; i < size; i++) {
                    ring[(h + i) & m] = null;
                }
                head = 0;
                size = 0;
                approxSize = 0;
            } finally {
                lock.unlock();
            }
        }

        void close() {
            consumerState.set(STATE_CLOSED);
            clear();
            Thread t = consumerThread;
            if (t != null) {
                LockSupport.unpark(t);
            }
        }

        boolean isClosed() {
            return consumerState.get() == STATE_CLOSED;
        }

        int size() {
            return approxSize;
        }

        long droppedCount() {
            return dropped.sum();
        }
    }

    private static final class Subscription implements AutoCloseable {
        private final long id;
        private final Set<String> topics;
        private final String singleTopic;
        private final Consumer<MindEvent> listener;
        private final Runnable onClose;

        private final BoundedDropOldestRing<MindEvent> ring;
        private final AtomicBoolean closed = new AtomicBoolean(false);
        private final LongAdder delivered = new LongAdder();
        private volatile Thread worker;

        Subscription(
                long id,
                Set<String> topics,
                int maxQueue,
                Consumer<MindEvent> listener,
                LongAdder totalDropped,
                Runnable onClose
        ) {
            this.id = id;
            this.topics = topics;
            this.singleTopic = (topics != null && topics.size() == 1) ? topics.iterator().next() : null;
            this.listener = listener;
            this.onClose = onClose;
            this.ring = new BoundedDropOldestRing<>(maxQueue, totalDropped);
        }

        void start() {
            Thread t = Thread.ofVirtual()
                    .name("oalgomind-event-sub-" + id)
                    .unstarted(this::runLoop);
            this.worker = t;
            this.ring.bindConsumerThread(t);
            if (closed.get()) {
                return;
            }
            t.start();
        }

        boolean offerDeferredWake(MindEvent event) {
            if (closed.get()) {
                return false;
            }
            if (singleTopic != null) {
                String t = event.topic();
                if (t == null || (!singleTopic.equals(t) && !singleTopic.equalsIgnoreCase(t))) {
                    return false;
                }
            } else if (!matchesTopic(event.topic(), topics)) {
                return false;
            }
            return ring.offerNoWake(event);
        }

        void wakeIfParked() {
            ring.wakeConsumerIfParked();
        }

        private void runLoop() {
            Object[] batch = new Object[Math.min(SUBSCRIBER_DRAIN_BATCH, Math.max(1, ring.capacity))];
            try {
                while (!closed.get() && !Thread.currentThread().isInterrupted()) {
                    int n = ring.drainInto(batch);
                    if (n == 0) {
                        ring.parkUntilAvailable();
                        continue;
                    }
                    for (int i = 0; i < n; i++) {
                        MindEvent ev = (MindEvent) batch[i];
                        batch[i] = null;
                        if (ev == null || closed.get()) {
                            continue;
                        }
                        try {
                            listener.accept(ev);
                            delivered.increment();
                        } catch (Throwable t) {
                            if (!closed.get()) {
                                LOG.warn("[oalgomind.sse] Event subscriber {} threw: {}", id, t.toString());
                            }
                        }
                    }
                }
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
            ring.close();
            Thread t = this.worker;
            if (t != null && t != Thread.currentThread()) {
                t.interrupt();
            }
        }
    }
}
