package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Specification for a strict BEFORE -> AFTER production check on a placed tech factory machine.
 */
public record FactoryCheckSpec(
        String label,
        int dx,
        int dy,
        int dz,
        String proofType,
        String nbtPath,
        String expectedItem,
        String direction,
        String note
) {
    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("label", label != null ? label : "");
        o.addProperty("dx", dx);
        o.addProperty("dy", dy);
        o.addProperty("dz", dz);
        o.addProperty("proof_type", proofType != null ? proofType : "");
        o.addProperty("nbt_path", nbtPath != null ? nbtPath : "");
        o.addProperty("expected_item", expectedItem != null ? expectedItem : "");
        o.addProperty("direction", direction != null ? direction : "increase");
        o.addProperty("note", note != null ? note : "");
        return o;
    }

    public static FactoryCheckSpec fromJson(JsonObject o) {
        return new FactoryCheckSpec(
                o.has("label") ? o.get("label").getAsString() : "",
                o.has("dx") ? o.get("dx").getAsInt() : 0,
                o.has("dy") ? o.get("dy").getAsInt() : 0,
                o.has("dz") ? o.get("dz").getAsInt() : 0,
                o.has("proof_type") ? o.get("proof_type").getAsString() : "",
                o.has("nbt_path") ? o.get("nbt_path").getAsString() : "",
                o.has("expected_item") ? o.get("expected_item").getAsString() : "",
                o.has("direction") ? o.get("direction").getAsString() : "increase",
                o.has("note") ? o.get("note").getAsString() : ""
        );
    }
}
