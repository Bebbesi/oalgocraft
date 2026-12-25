package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Thread-safe event publisher consumed by all OalgoMind subsystems.
 */
@FunctionalInterface
public interface MindEventSink {
    void publish(String topic, String severity, JsonObject data);

    default void info(String topic, JsonObject data) {
        publish(topic, "INFO", data);
    }

    default void warn(String topic, JsonObject data) {
        publish(topic, "WARN", data);
    }

    default void error(String topic, JsonObject data) {
        publish(topic, "ERROR", data);
    }
}
