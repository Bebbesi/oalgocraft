package com.latexcraft.v3.audio;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.utility.ShowerBowlLogic;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.sounds.JOrbisAudioStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Permanent audio balance, loudness, click-freedom, biome pacing, and Java anti-spam regression
 * suite for all 152 existing LatexCraft {@code .ogg} files, {@code sounds.json}, the 12 base
 * Latex Dimension biomes, and {@link LatexSoundThrottle} cooldown guards.
 */
class SoundBalanceRegressionTest {

    private static final double MAX_ALLOWED_PEAK_DBFS = -1.50;
    private static final double MIN_ALLOWED_PEAK_DBFS = -38.0;
    private static final float CLIPPING_THRESHOLD = 0.985F;
    private static final float MAX_EDGE_CLICK_AMPLITUDE = 0.015F;

    private static final double AMBIENT_MIN_RMS_DBFS = -24.0;
    private static final double AMBIENT_MAX_RMS_DBFS = -20.0;
    private static final double STANDARD_MAX_RMS_DBFS = -14.0;
    private static final double MOB_IDLE_MAX_RMS_DBFS = -17.5;

    private static final Set<String> AMBIENT_LOOP_EVENTS = Set.of(
            "dim_ambient_wind", "cave_deep_resonance", "portal_hum", "tank_hum",
            "vacbed_pump", "monitor_terminal_hum", "v3_holo_hum", "v7_beacon_hum",
            "v9_spore_drifter_hum"
    );

    private static final Set<String> AMBIENT_FX_EVENTS = Set.of(
            "dim_ambient_drip", "dim_crystal_chime", "crystal_cluster_chime",
            "specimen_jar_pulse", "goo_rain_whistle", "goo_rain_splash",
            "v9_goo_rain_splash", "v9_shooting_star_chime", "shower_spray",
            "goo_vent_hiss", "gas_mask_breath", "v7_cauldron_brew"
    );

    private static final Set<String> STEP_LOOP_AMBIENT_MAX_065_EVENTS = Set.of(
            "heel_click", "latex_squeak", "goo_squelch", "rubber_bounce", "leash_attach",
            "grate_clank", "pet_bowl_lap", "goo_heal_pulse", "latex_tree_fruit_pop",
            "valve_wheel_turn", "cross_latch", "vacbed_hiss", "vacbed_seal",
            "tank_splash_black", "tank_splash_white", "v3_pedestal_place",
            "v3_throne_chime", "v3_coral_chime", "v5_elixir_drink",
            "prowler_idle", "weaver_idle", "swooper_idle", "juggernaut_idle",
            "sentinel_idle", "hound_idle", "cultist_chant", "v3_aquatic_glide_bubble",
            "v4_moth_flutter", "v4_hummingbird_chirp", "v4_pup_squeak",
            "v4_beetle_chitter", "v4_koi_splash", "v4_wisp_chime",
            "v6_seahorse_chime", "v6_centipede_skitter", "v7_ribbon_call",
            "v7_beetle_rumble", "v7_axolotl_chirp", "v7_manta_glide", "v7_wraith_chime",
            "v8_steed_neigh", "v8_manta_mount_call", "v8_fox_chirp", "v8_owl_hoot",
            "v8_jelly_pulse", "v9_geode_crab_clack"
    );

    private static final List<String> BASE_12_BIOMES = List.of(
            "amethyst_crystal_savanna.json",
            "bioluminescent_abyss_canyon.json",
            "bioluminescent_geode_caverns.json",
            "containment_citadel_grounds.json",
            "crimson_resin_grottos.json",
            "latex_basin.json",
            "metallic_canopy_glades.json",
            "obsidian_magma_abyss.json",
            "obsidian_spire_highlands.json",
            "pearlescent_latex_marsh.json",
            "rubber_wastes.json",
            "velvet_rubber_forest.json"
    );

    private static final Pattern HIGH_PLAYSOUND_VOL =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaRoot;

    @BeforeAll
    static void locateModule() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        javaRoot = moduleRoot.resolve("src/main/java/com/latexcraft");
    }

    @Test
    void everyOggAssetMeetsPeakRmsZeroClippingAndZeroClickBounds() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        Map<String, String> oggToEvent = new HashMap<>();
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String eventId = entry.getKey();
            JsonArray arr = entry.getValue().getAsJsonObject().getAsJsonArray("sounds");
            for (JsonElement sEl : arr) {
                String ref = sEl.isJsonObject()
                        ? sEl.getAsJsonObject().get("name").getAsString()
                        : sEl.getAsString();
                if (ref.startsWith("latexcraft:")) {
                    oggToEvent.put(ref.substring("latexcraft:".length()), eventId);
                }
            }
        }

        Path soundsDir = assetsRoot.resolve("sounds");
        List<Path> oggs;
        try (Stream<Path> walk = Files.walk(soundsDir)) {
            oggs = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg"))
                    .sorted()
                    .toList();
        }
        assertTrue(oggs.size() >= 152, "Expected >= 152 OGG files, got " + oggs.size());

        List<String> violations = new ArrayList<>();
        for (Path ogg : oggs) {
            String rel = soundsDir.relativize(ogg).toString().replace('\\', '/');
            String relNoExt = rel.substring(0, rel.length() - 4);
            String ev = oggToEvent.getOrDefault(relNoExt, "");
            boolean isMusic = relNoExt.startsWith("music/");
            boolean isAmbient = AMBIENT_LOOP_EVENTS.contains(ev) || AMBIENT_FX_EVENTS.contains(ev);
            boolean isMobIdle = !isAmbient && !isMusic && (ev.endsWith("_idle")
                    || ev.startsWith("v4_")
                    || ev.equals("v8_owl_hoot")
                    || ev.equals("v8_fox_chirp")
                    || ev.equals("v8_jelly_pulse")
                    || ev.equals("v9_geode_crab_clack")
                    || ev.equals("cultist_chant"));

            float[] maxPeak = {0.0F};
            int[] clipCount = {0};
            double[] sumSq = {0.0};
            long[] sampleCount = {0L};
            float[] firstSample = {0.0F};
            float[] lastSample = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                if (Math.abs(fmt.getSampleRate() - 44100.0F) > 1.0F) {
                    violations.add(rel + ": non-44.1kHz sample rate " + fmt.getSampleRate());
                }
                if (!isMusic && fmt.getChannels() != 1) {
                    violations.add(rel + ": non-mono 3D SFX (" + fmt.getChannels() + " ch)");
                }
                FloatConsumer consumer = sample -> {
                    if (sampleCount[0] == 0L) {
                        firstSample[0] = sample;
                    }
                    lastSample[0] = sample;
                    sampleCount[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    if (abs >= CLIPPING_THRESHOLD) {
                        clipCount[0]++;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode complete stream
                }
            }

            double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / Math.max(1L, sampleCount[0]))));
            float edgeAmp = Math.max(Math.abs(firstSample[0]), Math.abs(lastSample[0]));
            float seamJump = Math.abs(lastSample[0] - firstSample[0]);

            if (clipCount[0] > 0) {
                violations.add(rel + ": clipping samples=" + clipCount[0]);
            }
            if (peakDb > MAX_ALLOWED_PEAK_DBFS) {
                violations.add(rel + ": peak " + fmt(peakDb) + " dBFS > " + MAX_ALLOWED_PEAK_DBFS);
            }
            if (peakDb < MIN_ALLOWED_PEAK_DBFS) {
                violations.add(rel + ": unexpectedly silent peak " + fmt(peakDb) + " dBFS");
            }
            if (edgeAmp > MAX_EDGE_CLICK_AMPLITUDE || seamJump > MAX_EDGE_CLICK_AMPLITUDE) {
                violations.add(rel + ": audible start/end/loop click edge=" + fmt(edgeAmp) + " seam=" + fmt(seamJump));
            }
            if (isAmbient) {
                if (rmsDb < AMBIENT_MIN_RMS_DBFS || rmsDb > AMBIENT_MAX_RMS_DBFS) {
                    violations.add(rel + " (" + ev + "): ambient RMS " + fmt(rmsDb)
                            + " dBFS outside [" + AMBIENT_MIN_RMS_DBFS + ", " + AMBIENT_MAX_RMS_DBFS + "]");
                }
            } else if (isMobIdle) {
                if (rmsDb > MOB_IDLE_MAX_RMS_DBFS) {
                    violations.add(rel + " (" + ev + "): mob idle RMS " + fmt(rmsDb)
                            + " dBFS > " + MOB_IDLE_MAX_RMS_DBFS);
                }
            } else if (!isMusic && rmsDb > STANDARD_MAX_RMS_DBFS) {
                violations.add(rel + " (" + ev + "): SFX RMS " + fmt(rmsDb)
                        + " dBFS > " + STANDARD_MAX_RMS_DBFS);
            }
        }
        assertEquals(List.of(), violations, "OGG audio loudness/click violations");
    }

    @Test
    void soundsJsonVolumesAndAttenuationDistancesAreBalanced() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        List<String> violations = new ArrayList<>();

        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String ev = entry.getKey();
            JsonArray arr = entry.getValue().getAsJsonObject().getAsJsonArray("sounds");
            for (JsonElement sEl : arr) {
                if (!sEl.isJsonObject()) {
                    violations.add(ev + ": must specify explicit volume & attenuation_distance object");
                    continue;
                }
                JsonObject obj = sEl.getAsJsonObject();
                double vol = obj.has("volume") ? obj.get("volume").getAsDouble() : 1.0;
                int atten = obj.has("attenuation_distance") ? obj.get("attenuation_distance").getAsInt() : 16;

                if (vol < 0.15 || vol > 0.90) {
                    violations.add(ev + ": volume " + vol + " outside calibrated [0.15, 0.90]");
                }
                if (atten < 8 || atten > 32) {
                    violations.add(ev + ": attenuation_distance " + atten + " outside calibrated [8, 32]");
                }
                if (AMBIENT_LOOP_EVENTS.contains(ev) || AMBIENT_FX_EVENTS.contains(ev)
                        || STEP_LOOP_AMBIENT_MAX_065_EVENTS.contains(ev)) {
                    if (vol > 0.65) {
                        violations.add(ev + ": ambient/step/idle volume " + vol + " > 0.65");
                    }
                }
            }
        }
        assertEquals(List.of(), violations, "sounds.json calibration violations");
    }

    @Test
    void baseTwelveBiomesHaveNonSpammyAmbientPacingAndNoLoopMoods() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        List<String> violations = new ArrayList<>();

        for (String name : BASE_12_BIOMES) {
            Path p = biomeDir.resolve(name);
            assertTrue(Files.isRegularFile(p), "Missing base biome: " + p);
            JsonObject root = parseNoBom(p);
            JsonObject amb = root.getAsJsonObject("attributes").getAsJsonObject("minecraft:audio/ambient_sounds");
            double chance = amb.getAsJsonObject("additions").get("tick_chance").getAsDouble();
            int moodDelay = amb.getAsJsonObject("mood").get("tick_delay").getAsInt();
            String moodSound = amb.getAsJsonObject("mood").get("sound").getAsString();

            if (chance > 0.0020) {
                violations.add(name + ": additions.tick_chance " + chance + " > 0.0020 (spammy)");
            }
            if (moodDelay < 6000) {
                violations.add(name + ": mood.tick_delay " + moodDelay + " < 6000");
            }
            if (moodSound.endsWith("dim_ambient_wind") || moodSound.endsWith("cave_deep_resonance")) {
                violations.add(name + ": mood.sound must not use continuous loop " + moodSound);
            }
        }
        assertEquals(List.of(), violations, "Biome ambient sound pacing violations");
    }

    @Test
    void latexSoundThrottleEnforcesEntitySpatialAndMobAntiSpamCooldowns() {
        LatexSoundThrottle.clearAll();

        // 1. Per-entity cooldown blocks 4-block straddling duplicates on the same tick and across cooldown window
        long entityHash = 0x123456789ABCDEF0L;
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(
                entityHash, LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH, 100L, 24L));
        assertFalse(LatexSoundThrottle.tryAcquireEntityCooldown(
                entityHash, LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH, 100L, 24L));
        assertFalse(LatexSoundThrottle.tryAcquireEntityCooldown(
                entityHash, LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH, 123L, 24L));
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(
                entityHash, LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH, 124L, 24L));

        // 2. Spatial cooldown de-stacks a 25-block portal cluster or 20-mob crowd into 1 sound per window
        int firedPortal = 0;
        for (int dx = 0; dx < 5; dx++) {
            for (int dy = 0; dy < 5; dy++) {
                if (LatexSoundThrottle.tryAcquireClientSpatialCooldown(
                        42, 100 + dx, 64 + dy, 200, 4, LatexSoundThrottle.CHANNEL_PORTAL_HUM, 500L, 100L)) {
                    firedPortal++;
                }
            }
        }
        assertEquals(1, firedPortal, "25 adjacent portal blocks must fire at most 1 portal_hum per 100-tick window");

        // 3. Mob crowd anti-chorus gate across 1,000 ticks with 15 mobs in the same 16x16x16 section
        int firedMobs = 0;
        for (long t = 0; t < 1000L; t++) {
            for (int m = 0; m < 15; m++) {
                if (LatexSoundThrottle.tryAcquireMobAmbientSpatialSlot(
                        77, 32 + (m % 4), 70, -16 + (m / 4), t, LatexSoundThrottle.MOB_AMBIENT_SPATIAL_COOLDOWN_TICKS)) {
                    firedMobs++;
                }
            }
        }
        assertEquals(20, firedMobs, "15 mobs over 1000 ticks must emit at most 1000/50 = 20 ambient voices");

        // 4. Clock rewind recovery & boss volume clamp
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(entityHash, LatexSoundThrottle.CHANNEL_GOO_TRAP_SQUELCH, 10L, 24L));
        assertEquals(LatexSoundThrottle.MAX_BOSS_CALL_VOLUME, LatexSoundThrottle.clampBossVolume(2.6F), 1e-6F);
        assertEquals(0.85F, LatexSoundThrottle.clampBossVolume(Float.NaN), 1e-6F);
    }

    @Test
    void javaCallersEnforceCooldownGuardsSaneVolumesAndDedicatedServerSafety() throws IOException {
        // 1. LatexSoundThrottle must remain strictly server-safe (zero client imports)
        String throttleSrc = readJava("v3/audio/LatexSoundThrottle.java");
        assertFalse(
                Pattern.compile("(?m)^\\s*import\\s+(?:net\\.minecraft\\.client\\.|com\\.latexcraft\\.(?:[^;]*\\.)?client\\.)")
                        .matcher(throttleSrc)
                        .find(),
                "LatexSoundThrottle must have zero net.minecraft.client or *.client.* imports");

        // 2. Key spam-prone blocks, fluids & apparatus MUST wire LatexSoundThrottle
        for (String rel : List.of(
                "block/LatexGooTrapBlock.java",
                "block/SolidGooBlock.java",
                "block/LatexDecorativeBlock.java",
                "v2/fluid/V2LiquidBlock.java",
                "v2/prison/ModPrisonBlocksV2.java",
                "v2/dimension/LatexPortalBlock.java",
                "v2/tank/LatexTankBlock.java",
                "v2/utility/LatexShowerBlockEntity.java",
                "v2/vacbed/VacbedSeatEntity.java",
                "v2/decor/DecorV8Block.java",
                "v2/decor/InteractiveStatueBannerBlock.java"
        )) {
            String src = readJava(rel);
            assertTrue(src.contains("LatexSoundThrottle."),
                    rel + " must enforce LatexSoundThrottle anti-spam guard");
        }

        // 3. Shower spray interval must match 2.65s clip (>= 48 ticks) to prevent overlapping audio
        assertTrue(ShowerBowlLogic.SHOWER_SOUND_INTERVAL_TICKS >= 48,
                "ShowerBowlLogic.SHOWER_SOUND_INTERVAL_TICKS too low: " + ShowerBowlLogic.SHOWER_SOUND_INTERVAL_TICKS);

        // 4. NightGooRainFx must enforce non-spammy splash & whistle cooldowns
        String rainSrc = readJava("v2/client/fx/NightGooRainFx.java");
        assertTrue(extractStaticInt(rainSrc, "MIN_TICKS_BETWEEN_SPLASH_SFX") >= 20,
                "NightGooRainFx splash SFX cooldown must be >= 20 ticks");
        assertTrue(extractStaticInt(rainSrc, "MIN_TICKS_BETWEEN_WHISTLE_SFX") >= 60,
                "NightGooRainFx whistle SFX cooldown must be >= 60 ticks");

        // 5. VelvetGlowMothEntity must NOT emit the 8-second DIM_AMBIENT_WIND biome loop as mob idle!
        String mothSrc = readJava("v2/mob/v4/sky/VelvetGlowMothEntity.java");
        assertFalse(mothSrc.contains("DIM_AMBIENT_WIND"),
                "VelvetGlowMothEntity must use V4_MOTH_FLUTTER, never DIM_AMBIENT_WIND");
        assertTrue(mothSrc.contains("V4_MOTH_FLUTTER"),
                "VelvetGlowMothEntity must wire V4_MOTH_FLUTTER");

        // 6. All Latex Dimension mob & boss Entity classes with getAmbientSound() must have spatial throttle + >=220 interval + no >1.20F playSound
        List<String> entityViolations = new ArrayList<>();
        int checkedEntities = 0;
        try (Stream<Path> walk = Files.walk(javaRoot.resolve("v2"))) {
            List<Path> entities = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith("Entity.java"))
                    .sorted()
                    .toList();
            for (Path ep : entities) {
                String src = Files.readString(ep, StandardCharsets.UTF_8);
                if (!src.contains("getAmbientSound()")) {
                    continue;
                }
                checkedEntities++;
                String name = ep.getFileName().toString();
                if (!src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)")) {
                    entityViolations.add(name + ": missing playAmbientSound() spatial throttle");
                }
                Matcher itvM = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;").matcher(src);
                if (!itvM.find() || Integer.parseInt(itvM.group(1)) < LatexSoundThrottle.MIN_RECOMMENDED_MOB_AMBIENT_INTERVAL) {
                    entityViolations.add(name + ": missing or too-low getAmbientSoundInterval() (<"
                            + LatexSoundThrottle.MIN_RECOMMENDED_MOB_AMBIENT_INTERVAL + ")");
                }
                Matcher volM = HIGH_PLAYSOUND_VOL.matcher(src);
                while (volM.find()) {
                    double v = Double.parseDouble(volM.group(1));
                    if (v > 1.20) {
                        entityViolations.add(name + ": excessive playSound volume " + v + "F > 1.20F");
                    }
                }
            }
        }
        assertTrue(checkedEntities >= 55, "Expected >= 55 mob/boss entities checked, got " + checkedEntities);
        assertEquals(List.of(), entityViolations, "Mob/boss audio balance violations");
    }

    private static int extractStaticInt(String src, String constantName) {
        Matcher m = Pattern.compile(constantName + "\\s*=\\s*(\\d+)").matcher(src);
        assertTrue(m.find(), "Missing constant " + constantName);
        return Integer.parseInt(m.group(1));
    }

    private static String readJava(String relPath) throws IOException {
        Path p = javaRoot.resolve(relPath);
        assertTrue(Files.isRegularFile(p), "Missing Java source: " + p);
        return Files.readString(p, StandardCharsets.UTF_8);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + path);
        return JsonParser.parseString(raw).getAsJsonObject();
    }

    private static String fmt(double val) {
        return String.format(java.util.Locale.ROOT, "%.2f", val);
    }
}
