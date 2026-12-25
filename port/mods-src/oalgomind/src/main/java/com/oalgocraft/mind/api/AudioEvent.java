package com.oalgocraft.mind.api;

import com.google.gson.JsonObject;

/**
 * Spatialized audio event captured from Minecraft's SoundEngine / PlaySoundEvent.
 */
public record AudioEvent(
        long timestampMs,
        String soundId,
        String source,
        String subtitle,
        double x,
        double y,
        double z,
        double distance,
        double relativeBearingDeg,
        double elevationDeg,
        float volume,
        float pitch,
        boolean relative,
        boolean looping,
        String category
) {
    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("ts", timestampMs);
        o.addProperty("soundId", soundId != null ? soundId : "");
        o.addProperty("source", source != null ? source : "");
        o.addProperty("subtitle", subtitle != null ? subtitle : "");
        o.addProperty("x", x);
        o.addProperty("y", y);
        o.addProperty("z", z);
        o.addProperty("distance", distance);
        o.addProperty("relativeBearingDeg", relativeBearingDeg);
        o.addProperty("elevationDeg", elevationDeg);
        o.addProperty("volume", volume);
        o.addProperty("pitch", pitch);
        o.addProperty("relative", relative);
        o.addProperty("looping", looping);
        o.addProperty("category", category != null ? category : "ambient");
        return o;
    }
}
