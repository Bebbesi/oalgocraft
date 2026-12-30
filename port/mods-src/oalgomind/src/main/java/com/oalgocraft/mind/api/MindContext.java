package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;
import java.util.Collections;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Decoupled service locator and RPC registry shared across all OalgoMind packages.
 * Allows parallel subsystems to register and discover each other without circular imports.
 */
public final class MindContext {
    public static final MindEventSink NOOP_SINK = (topic, severity, data) -> { };
    private static final MindContext INSTANCE = new MindContext();

    private final Map<Class<?>, Object> services = new ConcurrentHashMap<>();
    private final Map<String, RpcHandler> rpcHandlers = new ConcurrentHashMap<>();
    private final AtomicReference<MindEventSink> eventSink = new AtomicReference<>(NOOP_SINK);

    private MindContext() {
    }

    public static MindContext get() {
        return INSTANCE;
    }

    public <T> void registerService(Class<T> type, T instance) {
        if (type != null && instance != null) {
            services.put(type, instance);
        }
    }

    @SuppressWarnings("unchecked")
    public <T> Optional<T> findService(Class<T> type) {
        return Optional.ofNullable((T) services.get(type));
    }

    public <T> T getService(Class<T> type) {
        return findService(type).orElseThrow(
                () -> new IllegalStateException("Service not registered: " + type.getName()));
    }

    public void setEventSink(MindEventSink sink) {
        if (sink != null) {
            eventSink.set(sink);
        }
    }

    public MindEventSink events() {
        return eventSink.get();
    }

    public boolean hasEventSink() {
        return eventSink.get() != NOOP_SINK;
    }

    public void publish(String topic, String severity, JsonObject data) {
        eventSink.get().publish(topic, severity, data);
    }

    public void registerRpc(String method, RpcHandler handler) {
        if (method != null && !method.isBlank() && handler != null) {
            rpcHandlers.put(method, handler);
        }
    }

    public Optional<RpcHandler> getRpc(String method) {
        return method == null ? Optional.empty() : Optional.ofNullable(rpcHandlers.get(method));
    }

    public Set<String> listRpcMethods() {
        return Collections.unmodifiableSet(new TreeSet<>(rpcHandlers.keySet()));
    }

    public void resetForTests() {
        services.clear();
        rpcHandlers.clear();
        eventSink.set(NOOP_SINK);
    }
}
