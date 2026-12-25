package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;

/**
 * Tick-driven cancellable multi-tick task executed by the OalgoMind TaskManager.
 */
public interface MindTask {
    enum Status {
        PENDING,
        RUNNING,
        SUCCEEDED,
        FAILED,
        CANCELLED
    }

    String id();

    String type();

    Status status();

    /** Progress normalized to [0.0, 1.0]. */
    double progress();

    /** Advance task by one client tick on the render/client thread. */
    void tick(Minecraft mc);

    /** Cooperatively cancel this task. */
    void cancel();

    /** Structured task outcome or live telemetry snapshot. */
    JsonObject resultJson();

    default String errorMessage() {
        return "";
    }

    default boolean isDone() {
        Status s = status();
        return s == Status.SUCCEEDED || s == Status.FAILED || s == Status.CANCELLED;
    }

    default JsonObject toSummaryJson() {
        JsonObject o = new JsonObject();
        o.addProperty("id", id());
        o.addProperty("type", type());
        o.addProperty("status", status().name());
        o.addProperty("progress", progress());
        o.addProperty("error", errorMessage());
        o.add("result", resultJson() != null ? resultJson() : new JsonObject());
        return o;
    }
}
