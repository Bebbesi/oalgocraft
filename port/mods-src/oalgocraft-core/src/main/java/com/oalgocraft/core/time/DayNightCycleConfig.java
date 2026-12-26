package com.oalgocraft.core.time;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.OalgoCraft;
import net.neoforged.fml.loading.FMLPaths;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Configuration for the asymmetric Overworld day/night cycle ({@code config/oalgocraft/day_night_cycle.json}).
 * <p>
 * Defaults keep the canonical 24,000-tick day period intact while running daytime at {@code 2/3}x
 * (15 real minutes for 12,000 ticks) and nighttime at {@code 2.0}x (5 real minutes for 12,000 ticks),
 * yielding a 20-minute total cycle (75% day / 25% night) without altering any other game system.
 */
public final class DayNightCycleConfig {
    public static final long TICKS_PER_DAY = 24_000L;
    public static final float DEFAULT_DAY_RATE = 2.0F / 3.0F;
    public static final float DEFAULT_NIGHT_RATE = 2.0F;
    public static final int DEFAULT_NIGHT_START_TICK = 12_000;
    public static final int DEFAULT_NIGHT_END_TICK = 24_000;
    public static final float MIN_RATE = 0.05F;
    public static final float MAX_RATE = 100.0F;

    private static final Gson PRETTY_GSON = new GsonBuilder().setPrettyPrinting().create();
    private static volatile DayNightCycleConfig active = defaults();

    private final boolean enabled;
    private final float dayRate;
    private final float nightRate;
    private final int nightStartTick;
    private final int nightEndTick;

    public DayNightCycleConfig(
            boolean enabled,
            float dayRate,
            float nightRate,
            int nightStartTick,
            int nightEndTick
    ) {
        this.enabled = enabled;
        this.dayRate = sanitizeRate(dayRate, DEFAULT_DAY_RATE, "dayRate");
        this.nightRate = sanitizeRate(nightRate, DEFAULT_NIGHT_RATE, "nightRate");
        this.nightStartTick = clampTick(nightStartTick);
        this.nightEndTick = clampTick(nightEndTick);
    }

    public static DayNightCycleConfig defaults() {
        return new DayNightCycleConfig(
                true,
                DEFAULT_DAY_RATE,
                DEFAULT_NIGHT_RATE,
                DEFAULT_NIGHT_START_TICK,
                DEFAULT_NIGHT_END_TICK
        );
    }

    public static DayNightCycleConfig current() {
        return active;
    }

    public static void setActive(DayNightCycleConfig config) {
        if (config != null) {
            active = config;
        }
    }

    public static Path configFile() {
        String override = System.getProperty("oalgocraft.dayNightCycleFile");
        if (override != null && !override.isBlank()) {
            return Path.of(override);
        }
        return FMLPaths.CONFIGDIR.get().resolve("oalgocraft").resolve("day_night_cycle.json");
    }

    public static DayNightCycleConfig loadServer() {
        Path p = configFile();
        try {
            if (Files.isRegularFile(p)) {
                DayNightCycleConfig parsed = parse(Files.readString(p, StandardCharsets.UTF_8));
                active = parsed;
                OalgoCraft.LOG.info(
                        "[oalgocraft] day/night cycle config: enabled={}, dayRate={}, nightRate={}, nightTicks=[{}, {})",
                        parsed.enabled, parsed.dayRate, parsed.nightRate, parsed.nightStartTick, parsed.nightEndTick
                );
                return parsed;
            }
            DayNightCycleConfig def = defaults();
            writeDefaultFile(p, def);
            active = def;
            OalgoCraft.LOG.info(
                    "[oalgocraft] day/night cycle config: enabled={}, dayRate={}, nightRate={}, nightTicks=[{}, {})",
                    def.enabled, def.dayRate, def.nightRate, def.nightStartTick, def.nightEndTick
            );
            return def;
        } catch (IOException | RuntimeException e) {
            OalgoCraft.LOG.warn("[oalgocraft] failed to load {} (using defaults): {}", p, e.getMessage());
            DayNightCycleConfig def = defaults();
            active = def;
            return def;
        }
    }

    public static DayNightCycleConfig parse(String json) {
        JsonObject root = JsonParser.parseString(json).getAsJsonObject();
        DayNightCycleConfig def = defaults();
        boolean enabled = readBoolean(root, "enabled", def.enabled);
        float dayRate = readFloat(root, "dayRate", def.dayRate);
        float nightRate = readFloat(root, "nightRate", def.nightRate);
        int nightStartTick = readInt(root, "nightStartTick", def.nightStartTick);
        int nightEndTick = readInt(root, "nightEndTick", def.nightEndTick);
        return new DayNightCycleConfig(enabled, dayRate, nightRate, nightStartTick, nightEndTick);
    }

    public String toJson() {
        JsonObject obj = new JsonObject();
        obj.addProperty("enabled", this.enabled);
        obj.addProperty("dayRate", this.dayRate);
        obj.addProperty("nightRate", this.nightRate);
        obj.addProperty("nightStartTick", this.nightStartTick);
        obj.addProperty("nightEndTick", this.nightEndTick);
        return PRETTY_GSON.toJson(obj) + "\n";
    }

    public boolean enabled() {
        return this.enabled;
    }

    public float dayRate() {
        return this.dayRate;
    }

    public float nightRate() {
        return this.nightRate;
    }

    public int nightStartTick() {
        return this.nightStartTick;
    }

    public int nightEndTick() {
        return this.nightEndTick;
    }

    public boolean isNight(long totalTicks) {
        if (this.nightStartTick == this.nightEndTick) {
            return false;
        }
        int timeOfDay = (int) Math.floorMod(totalTicks, TICKS_PER_DAY);
        if (this.nightStartTick < this.nightEndTick) {
            return timeOfDay >= this.nightStartTick && timeOfDay < this.nightEndTick;
        }
        return timeOfDay >= this.nightStartTick || timeOfDay < this.nightEndTick;
    }

    public float rateForTime(long totalTicks) {
        return isNight(totalTicks) ? this.nightRate : this.dayRate;
    }

    private static float sanitizeRate(float rate, float fallback, String fieldName) {
        if (!Float.isFinite(rate) || rate <= 0.0F) {
            OalgoCraft.LOG.warn("[oalgocraft] invalid {}={} in day_night_cycle.json; falling back to {}",
                    fieldName, rate, fallback);
            return fallback;
        }
        if (rate < MIN_RATE) {
            return MIN_RATE;
        }
        if (rate > MAX_RATE) {
            return MAX_RATE;
        }
        return rate;
    }

    private static int clampTick(int tick) {
        if (tick < 0) {
            return 0;
        }
        if (tick > (int) TICKS_PER_DAY) {
            return (int) TICKS_PER_DAY;
        }
        return tick;
    }

    private static void writeDefaultFile(Path path, DayNightCycleConfig config) {
        try {
            Path parent = path.getParent();
            if (parent != null) {
                Files.createDirectories(parent);
            }
            Files.writeString(path, config.toJson(), StandardCharsets.UTF_8);
        } catch (IOException | RuntimeException e) {
            OalgoCraft.LOG.warn("[oalgocraft] could not write default {}: {}", path, e.getMessage());
        }
    }

    private static boolean readBoolean(JsonObject obj, String key, boolean fallback) {
        JsonElement el = obj.get(key);
        if (el == null || !el.isJsonPrimitive() || !el.getAsJsonPrimitive().isBoolean()) {
            return fallback;
        }
        return el.getAsBoolean();
    }

    private static float readFloat(JsonObject obj, String key, float fallback) {
        JsonElement el = obj.get(key);
        if (el == null || !el.isJsonPrimitive() || !el.getAsJsonPrimitive().isNumber()) {
            return fallback;
        }
        return el.getAsFloat();
    }

    private static int readInt(JsonObject obj, String key, int fallback) {
        JsonElement el = obj.get(key);
        if (el == null || !el.isJsonPrimitive() || !el.getAsJsonPrimitive().isNumber()) {
            return fallback;
        }
        return el.getAsInt();
    }
}
