package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Immutable event emitted onto the OalgoMind real-time event bus (SSE / TCP NDJSON / ring buffer).
 */
public record MindEvent(long seq, long timestampMs, String topic, String severity, JsonObject data) {
    public JsonObject toJson() {
        JsonObject obj = new JsonObject();
        obj.addProperty("seq", seq);
        obj.addProperty("ts", timestampMs);
        obj.addProperty("topic", topic != null ? topic : "general");
        obj.addProperty("severity", severity != null ? severity : "INFO");
        obj.add("data", data != null ? data.deepCopy() : new JsonObject());
        return obj;
    }
}
