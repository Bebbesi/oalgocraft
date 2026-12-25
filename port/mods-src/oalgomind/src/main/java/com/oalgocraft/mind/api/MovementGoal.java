package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Immutable navigation target and policy for 3D pathfinding and execution.
 */
public record MovementGoal(
        double x,
        double y,
        double z,
        double tolerance,
        boolean allowDig,
        boolean allowPlace,
        boolean allowFly,
        boolean allowParkour,
        boolean avoidHazards,
        int maxTicks
) {
    public static MovementGoal of(double x, double y, double z) {
        return new MovementGoal(x, y, z, 1.0, false, false, false, true, true, 600);
    }

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("x", x);
        o.addProperty("y", y);
        o.addProperty("z", z);
        o.addProperty("tolerance", tolerance);
        o.addProperty("allowDig", allowDig);
        o.addProperty("allowPlace", allowPlace);
        o.addProperty("allowFly", allowFly);
        o.addProperty("allowParkour", allowParkour);
        o.addProperty("avoidHazards", avoidHazards);
        o.addProperty("maxTicks", maxTicks);
        return o;
    }

    public static MovementGoal fromJson(JsonObject o) {
        return new MovementGoal(
                o.get("x").getAsDouble(),
                o.get("y").getAsDouble(),
                o.get("z").getAsDouble(),
                o.has("tolerance") ? o.get("tolerance").getAsDouble() : 1.0,
                o.has("allowDig") && o.get("allowDig").getAsBoolean(),
                o.has("allowPlace") && o.get("allowPlace").getAsBoolean(),
                o.has("allowFly") && o.get("allowFly").getAsBoolean(),
                !o.has("allowParkour") || o.get("allowParkour").getAsBoolean(),
                !o.has("avoidHazards") || o.get("avoidHazards").getAsBoolean(),
                o.has("maxTicks") ? o.get("maxTicks").getAsInt() : 600
        );
    }
}
