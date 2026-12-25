package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;

/**
 * Immutable waypoint in a 3D A* path returned by {@link Pathfinder3D}.
 */
public record PathNode(
        int x,
        int y,
        int z,
        Action action,
        double gCost,
        double hCost,
        double stepCost,
        List<BlockPos3> breakBlocks,
        List<BlockPos3> placeBlocks,
        List<BlockPos3> interactBlocks,
        String note
) {
    public PathNode {
        action = action != null ? action : Action.WALK;
        breakBlocks = breakBlocks != null ? List.copyOf(breakBlocks) : List.of();
        placeBlocks = placeBlocks != null ? List.copyOf(placeBlocks) : List.of();
        interactBlocks = interactBlocks != null ? List.copyOf(interactBlocks) : List.of();
        note = note != null ? note : "";
    }

    /**
     * Supported navigation primitives executed by {@code NavigationTask}.
     */
    public enum Action {
        START,
        WALK,
        SPRINT,
        JUMP_UP,
        DROP,
        PARKOUR,
        CLIMB,
        SWIM,
        DOOR,
        BRIDGE,
        PILLAR,
        DIG,
        FLY
    }

    /**
     * Pure-Java immutable 3D integer block coordinate (avoids Minecraft class coupling in tests).
     */
    public record BlockPos3(int x, int y, int z) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            return o;
        }
    }

    public double fCost() {
        return gCost + hCost;
    }

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("x", x);
        o.addProperty("y", y);
        o.addProperty("z", z);
        o.addProperty("action", action.name());
        o.addProperty("gCost", round3(gCost));
        o.addProperty("hCost", round3(hCost));
        o.addProperty("stepCost", round3(stepCost));
        o.addProperty("fCost", round3(fCost()));
        if (!breakBlocks.isEmpty()) {
            JsonArray arr = new JsonArray();
            for (BlockPos3 p : breakBlocks) {
                arr.add(p.toJson());
            }
            o.add("breakBlocks", arr);
        }
        if (!placeBlocks.isEmpty()) {
            JsonArray arr = new JsonArray();
            for (BlockPos3 p : placeBlocks) {
                arr.add(p.toJson());
            }
            o.add("placeBlocks", arr);
        }
        if (!interactBlocks.isEmpty()) {
            JsonArray arr = new JsonArray();
            for (BlockPos3 p : interactBlocks) {
                arr.add(p.toJson());
            }
            o.add("interactBlocks", arr);
        }
        if (!note.isEmpty()) {
            o.addProperty("note", note);
        }
        return o;
    }

    static double round3(double v) {
        if (!Double.isFinite(v)) {
            return v;
        }
        return Math.rint(v * 1000.0) / 1000.0;
    }
}
