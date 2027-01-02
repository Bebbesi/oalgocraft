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
import java.util.LinkedHashMap;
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
 * Permanent master audio balance, loudness, click-freedom, 62-biome pacing, 100-entity anti-spam,
 * and 9-machine spatial throttling regression suite across 100% of LatexCraft Omega:
 * <ul>
 *   <li>All 213 {@code .ogg} files (44.1 kHz mono Vorbis, peak &lt;= -1.5 dBFS, RMS &lt;= -14.0 dBFS,
 *       ambient in [-24.0, -20.0] dBFS, mob/boss idle &lt;= -17.5 dBFS, 0 clips, 0 edge/loop clicks)</li>
 *   <li>All 200 {@code sounds.json} events (explicit volume in [0.15, 0.86], attenuation in [8, 32],
 *       ambient/idle/step/machine &lt;= 0.65, 100% EN+IT subtitle parity)</li>
 *   <li>All 62 Latex Dimension biome JSONs (additions &lt;= 0.0024, mood delay &gt;= 4400,
 *       background_music min_delay &gt;= 4800, zero continuous loops used as mood sounds)</li>
 *   <li>All 100 living mob &amp; boss classes (61 legacy + 39 Wave 2: 6 Giant Bosses + 33 Wave 2 mobs):
 *       {@link LatexSoundThrottle} gating, {@code getAmbientSoundInterval() >= 260},
 *       {@code getSoundVolume() <= 0.85F}, and all {@code playSound} volumes &lt;= 1.15F across the entire mod</li>
 *   <li>All 9 V3 industrial machines, legacy Vulcanizer, fluids, and spam-prone blocks</li>
 * </ul>
 */
class SoundBalanceRegressionTest {

    private static final int EXPECTED_OGG_COUNT = 213;
    private static final int EXPECTED_SOUND_EVENT_COUNT = 200;
    private static final int EXPECTED_BIOME_COUNT = 62;
    private static final int EXPECTED_LEGACY_LIVING_COUNT = 61;
    private static final int EXPECTED_WAVE2_LIVING_COUNT = 39;
    private static final int EXPECTED_TOTAL_LIVING_COUNT =
            EXPECTED_LEGACY_LIVING_COUNT + EXPECTED_WAVE2_LIVING_COUNT;

    private static final double MAX_ALLOWED_PEAK_DBFS = -1.50;
    private static final double MIN_ALLOWED_PEAK_DBFS = -38.0;
    private static final float CLIPPING_THRESHOLD = 0.985F;
    private static final float MAX_EDGE_CLICK_AMPLITUDE = 0.015F;

    private static final double AMBIENT_MIN_RMS_DBFS = -24.0;
    private static final double AMBIENT_MAX_RMS_DBFS = -20.0;
    private static final double STANDARD_MAX_RMS_DBFS = -14.0;
    private static final double MOB_IDLE_MAX_RMS_DBFS = -17.5;

    private static final double MAX_SOUNDS_JSON_VOLUME = 0.86;
    private static final double MIN_SOUNDS_JSON_VOLUME = 0.15;
    private static final int MIN_ATTENUATION_DISTANCE = 8;
    private static final int MAX_ATTENUATION_DISTANCE = 32;

    private static final int MIN_ENTITY_AMBIENT_INTERVAL = 260;
    private static final double MAX_ENTITY_SOUND_VOLUME = 0.85;
    private static final double MAX_PLAYSOUND_CALL_VOLUME = 1.15;

    private static final Set<String> AMBIENT_LOOP_EVENTS = Set.of(
            "dim_ambient_wind", "cave_deep_resonance", "portal_hum", "tank_hum",
            "vacbed_pump", "monitor_terminal_hum", "v3_holo_hum", "v7_beacon_hum",
            "v9_spore_drifter_hum", "vulcanizer_industrial_hum"
    );

    private static final Set<String> AMBIENT_FX_EVENTS = Set.of(
            "dim_ambient_drip", "dim_crystal_chime", "crystal_cluster_chime",
            "specimen_jar_pulse", "goo_rain_whistle", "goo_rain_splash",
            "v9_goo_rain_splash", "v9_shooting_star_chime", "shower_spray",
            "goo_vent_hiss", "gas_mask_breath", "v7_cauldron_brew",
            "polymer_extruder_press"
    );

    private static final Set<String> WAVE2_IDLE_AMBIENT_EVENTS = Set.of(
            "v3_goomother_idle",
            "v3_inquisitor_chant",
            "v3_juggernaut_idle",
            "v3_kraken_ambient",
            "v3_leviathan_ambient",
            "v3_seraph_idle",
            "v3_cavern_echo_stalker_idle",
            "v3_goo_mimic_chest_idle",
            "v3_subterranean_drill_worm_idle",
            "v3_ferro_polymer_sentinel_pulse",
            "v3_prismatic_crystal_stag_chime",
            "v3_chrome_drone_automaton_scan"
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
            "v8_jelly_pulse", "v9_geode_crab_clack",
            // Wave 2 V3 bosses, mobs & industrial machines
            "vulcanizer_industrial_hum", "polymer_extruder_press",
            "v3_goomother_idle", "v3_inquisitor_chant", "v3_juggernaut_idle",
            "v3_kraken_ambient", "v3_leviathan_ambient", "v3_seraph_idle",
            "v3_cavern_echo_stalker_idle", "v3_goo_mimic_chest_idle",
            "v3_subterranean_drill_worm_idle", "v3_ferro_polymer_sentinel_pulse",
            "v3_prismatic_crystal_stag_chime", "v3_chrome_drone_automaton_scan"
    );

    private static final Set<String> BASE_12_BIOMES = Set.of(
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

    private static final Set<String> LIVING_BASE_CLASSES = Set.of(
            "Mob", "PathfinderMob", "Monster", "Animal", "WaterAnimal", "AbstractFish",
            "AbstractSchoolingFish", "FlyingMob", "AmbientCreature", "TamableAnimal",
            "LivingEntity", "Golem", "AbstractGolem", "AbstractHorse", "NeutralMob",
            "AgeableMob", "ShoulderRidingEntity", "Dolphin", "Squid", "GlowSquid",
            "Bat", "Bee", "Slime", "Phantom", "Spider", "Zombie", "Skeleton",
            "Wolf", "Cat", "Fox", "Axolotl"
    );

    private static final Pattern CLASS_DECL_PATTERN = Pattern.compile(
            "\\b(?:public\\s+)?(?:final\\s+|abstract\\s+)?class\\s+(\\w+)(?:\\s+extends\\s+([\\w.<>]+))?");
    private static final Pattern STATIC_NUM_CONST_PATTERN = Pattern.compile(
            "static\\s+final\\s+(?:int|long|float|double)\\s+(\\w+)\\s*=\\s*([0-9_]+(?:\\.[0-9_]+)?)[fFlLdD]?\\s*;");
    private static final Pattern AMBIENT_INTERVAL_PATTERN = Pattern.compile(
            "getAmbientSoundInterval\\s*\\(\\s*\\)\\s*\\{([^}]*)}", Pattern.DOTALL);
    private static final Pattern SOUND_VOLUME_PATTERN = Pattern.compile(
            "getSoundVolume\\s*\\(\\s*\\)\\s*\\{([^}]*)}", Pattern.DOTALL);
    private static final Pattern RETURN_EXPR_PATTERN = Pattern.compile("return\\s+([^;]+);");
    private static final Pattern PLAY_SOUND_CALL_PATTERN = Pattern.compile("\\b(playSound|playLocalSound)\\s*\\(");
    private static final Pattern LITERAL_NUMBER_PATTERN = Pattern.compile("^([0-9_]+(?:\\.[0-9_]+)?)[fFlLdD]?$");
    private static final Pattern FLOAT_IN_EXPR_PATTERN = Pattern.compile("(?<![A-Za-z0-9_])(\\d+\\.\\d+)[fF]?");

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
        assertEquals(EXPECTED_OGG_COUNT, oggs.size(),
                "Expected exact " + EXPECTED_OGG_COUNT + " OGG files across LatexCraft Omega");

        List<String> violations = new ArrayList<>();
        for (Path ogg : oggs) {
            String rel = soundsDir.relativize(ogg).toString().replace('\\', '/');
            String relNoExt = rel.substring(0, rel.length() - 4);
            String ev = oggToEvent.getOrDefault(relNoExt, "");
            if (ev.isEmpty()) {
                violations.add(rel + ": orphan OGG not referenced in sounds.json");
            }
            boolean isMusic = relNoExt.startsWith("music/");
            boolean isAmbient = AMBIENT_LOOP_EVENTS.contains(ev) || AMBIENT_FX_EVENTS.contains(ev);
            boolean isMobIdle = !isAmbient && !isMusic && (ev.endsWith("_idle")
                    || WAVE2_IDLE_AMBIENT_EVENTS.contains(ev)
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
                if (fmt.getChannels() != 1) {
                    violations.add(rel + ": non-mono Vorbis (" + fmt.getChannels() + " ch)");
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
                    violations.add(rel + " (" + ev + "): mob/boss idle RMS " + fmt(rmsDb)
                            + " dBFS > " + MOB_IDLE_MAX_RMS_DBFS);
                }
            } else if (rmsDb > STANDARD_MAX_RMS_DBFS) {
                violations.add(rel + " (" + ev + "): RMS " + fmt(rmsDb)
                        + " dBFS > " + STANDARD_MAX_RMS_DBFS);
            }
        }
        assertEquals(List.of(), violations, "OGG audio loudness/click violations");
    }

    @Test
    void soundsJsonVolumesAttenuationAndBilingualSubtitlesAreBalanced() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));
        assertEquals(EXPECTED_SOUND_EVENT_COUNT, soundsJson.size(),
                "Expected exact " + EXPECTED_SOUND_EVENT_COUNT + " sounds.json events");

        List<String> violations = new ArrayList<>();
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String ev = entry.getKey();
            JsonObject evObj = entry.getValue().getAsJsonObject();

            String expectedSub = "subtitles.latexcraft." + ev;
            if (!evObj.has("subtitle") || !expectedSub.equals(evObj.get("subtitle").getAsString())) {
                violations.add(ev + ": missing or mismatched subtitle key (expected " + expectedSub + ")");
            } else {
                if (!enUs.has(expectedSub) || enUs.get(expectedSub).getAsString().isBlank()) {
                    violations.add(ev + ": missing/blank en_us.json subtitle " + expectedSub);
                }
                if (!itIt.has(expectedSub) || itIt.get(expectedSub).getAsString().isBlank()) {
                    violations.add(ev + ": missing/blank it_it.json subtitle " + expectedSub);
                }
            }

            JsonArray arr = evObj.getAsJsonArray("sounds");
            if (arr == null || arr.isEmpty()) {
                violations.add(ev + ": empty sounds array");
                continue;
            }
            for (JsonElement sEl : arr) {
                if (!sEl.isJsonObject()) {
                    violations.add(ev + ": must specify explicit volume & attenuation_distance object");
                    continue;
                }
                JsonObject obj = sEl.getAsJsonObject();
                if (!obj.has("volume")) {
                    violations.add(ev + ": missing explicit volume");
                    continue;
                }
                if (!obj.has("attenuation_distance")) {
                    violations.add(ev + ": missing explicit attenuation_distance");
                    continue;
                }
                double vol = obj.get("volume").getAsDouble();
                int atten = obj.get("attenuation_distance").getAsInt();

                if (vol < MIN_SOUNDS_JSON_VOLUME || vol > MAX_SOUNDS_JSON_VOLUME) {
                    violations.add(ev + ": volume " + vol + " outside calibrated ["
                            + MIN_SOUNDS_JSON_VOLUME + ", " + MAX_SOUNDS_JSON_VOLUME + "]");
                }
                if (atten < MIN_ATTENUATION_DISTANCE || atten > MAX_ATTENUATION_DISTANCE) {
                    violations.add(ev + ": attenuation_distance " + atten + " outside calibrated ["
                            + MIN_ATTENUATION_DISTANCE + ", " + MAX_ATTENUATION_DISTANCE + "]");
                }
                if (AMBIENT_LOOP_EVENTS.contains(ev) || AMBIENT_FX_EVENTS.contains(ev)
                        || STEP_LOOP_AMBIENT_MAX_065_EVENTS.contains(ev)) {
                    if (vol > 0.65) {
                        violations.add(ev + ": ambient/step/idle/machine volume " + vol + " > 0.65");
                    }
                }
            }
        }
        assertEquals(List.of(), violations, "sounds.json calibration & subtitle violations");
    }

    @Test
    void allSixtyTwoBiomesHaveNonSpammyAmbientPacingMusicDelayAndNoLoopMoods() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        Map<String, Double> maxDurationByEvent = computeMaxEventDurationsSeconds(soundsJson);

        Path biomeDir = dataRoot.resolve("worldgen/biome");
        List<Path> biomeFiles;
        try (Stream<Path> walk = Files.list(biomeDir)) {
            biomeFiles = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
        assertEquals(EXPECTED_BIOME_COUNT, biomeFiles.size(),
                "Expected exact " + EXPECTED_BIOME_COUNT + " biome JSONs in data/latexcraft/worldgen/biome");

        List<String> violations = new ArrayList<>();
        for (Path p : biomeFiles) {
            String name = p.getFileName().toString();
            JsonObject root = parseNoBom(p);
            JsonObject attrs = root.getAsJsonObject("attributes");
            if (attrs == null) {
                violations.add(name + ": missing attributes object");
                continue;
            }
            JsonObject amb = attrs.getAsJsonObject("minecraft:audio/ambient_sounds");
            if (amb == null) {
                violations.add(name + ": missing minecraft:audio/ambient_sounds");
                continue;
            }

            double maxChance = BASE_12_BIOMES.contains(name) ? 0.0020 : 0.0024;
            int minMoodDelay = BASE_12_BIOMES.contains(name) ? 6000 : 4400;

            JsonObject additions = amb.getAsJsonObject("additions");
            double chance = additions.get("tick_chance").getAsDouble();
            if (chance <= 0.0 || chance > maxChance) {
                violations.add(name + ": additions.tick_chance " + chance + " > " + maxChance + " (spammy)");
            }

            JsonObject mood = amb.getAsJsonObject("mood");
            int moodDelay = mood.get("tick_delay").getAsInt();
            String moodSound = mood.get("sound").getAsString();
            if (moodDelay < minMoodDelay) {
                violations.add(name + ": mood.tick_delay " + moodDelay + " < " + minMoodDelay);
            }
            if (moodSound.startsWith("latexcraft:")) {
                String moodEvent = moodSound.substring("latexcraft:".length());
                if (AMBIENT_LOOP_EVENTS.contains(moodEvent)) {
                    violations.add(name + ": mood.sound must not use continuous loop event " + moodSound);
                }
                double dur = maxDurationByEvent.getOrDefault(moodEvent, 0.0);
                if (dur >= 6.0) {
                    violations.add(name + ": mood.sound " + moodSound + " duration " + fmt(dur) + "s >= 6.0s loop");
                }
            }

            JsonObject bgm = attrs.getAsJsonObject("minecraft:audio/background_music");
            if (bgm == null || !bgm.has("default")) {
                violations.add(name + ": missing minecraft:audio/background_music.default");
            } else {
                JsonObject defBgm = bgm.getAsJsonObject("default");
                int minDelay = defBgm.get("min_delay").getAsInt();
                int maxDelay = defBgm.get("max_delay").getAsInt();
                if (minDelay < 4800) {
                    violations.add(name + ": background_music.min_delay " + minDelay + " < 4800");
                }
                if (maxDelay < minDelay) {
                    violations.add(name + ": background_music.max_delay " + maxDelay + " < min_delay " + minDelay);
                }
            }
        }
        assertEquals(List.of(), violations, "62-biome ambient/music pacing violations");
    }

    @Test
    void latexSoundThrottleEnforcesEntitySpatialMobAndMachineAntiSpamCooldowns() {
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

        // 2. Spatial cooldown de-stacks a 25-block portal cluster into 1 sound per window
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

        // 4. Factory hall de-stacking: 16 active V3 machines in one 8x8x8 cell emit at most 1 hum per window
        int firedMachines = 0;
        for (int dx = 0; dx < 4; dx++) {
            for (int dz = 0; dz < 4; dz++) {
                if (LatexSoundThrottle.tryAcquireClientSpatialCooldown(
                        77, 64 + dx, 64, 64 + dz, 3,
                        LatexSoundThrottle.CHANNEL_MACHINE_AMBIENT,
                        1000L, LatexSoundThrottle.MACHINE_AMBIENT_COOLDOWN_TICKS)) {
                    firedMachines++;
                }
            }
        }
        assertEquals(1, firedMachines, "16 machines in an 8x8x8 cell must emit at most 1 ambient hum per 60-tick window");

        // 5. Clock rewind recovery & boss volume clamp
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

        // 2. Key spam-prone blocks, fluids, apparatus & industrial machines MUST wire LatexSoundThrottle
        for (String rel : List.of(
                "block/LatexGooTrapBlock.java",
                "block/SolidGooBlock.java",
                "block/LatexDecorativeBlock.java",
                "machine/VulcanizerBlock.java",
                "v2/fluid/V2LiquidBlock.java",
                "v2/prison/ModPrisonBlocksV2.java",
                "v2/dimension/LatexPortalBlock.java",
                "v2/tank/LatexTankBlock.java",
                "v2/utility/LatexShowerBlockEntity.java",
                "v2/vacbed/VacbedSeatEntity.java",
                "v2/decor/DecorV8Block.java",
                "v2/decor/InteractiveStatueBannerBlock.java",
                "v3/machine/foundry/MoltenFoundryBlock.java",
                "v3/machine/foundry/SteelLaminatorBlock.java",
                "v3/machine/refinery/CuringAutoclaveBlock.java",
                "v3/machine/refinery/PolymerCentrifugeBlock.java",
                "v3/machine/vulcanizer/IndustrialVulcanizerBlock.java",
                "v3/machine/vulcanizer/IndustrialVulcanizerBlockEntity.java",
                "v3/machine/vulcanizer/PolymerExtruderBlockEntity.java"
        )) {
            String src = readJava(rel);
            assertTrue(src.contains("LatexSoundThrottle."),
                    rel + " must enforce LatexSoundThrottle anti-spam guard");
        }

        // 2b. Synthesis V3 machines & Molten Latex fluid must enforce their explicit sound cooldown/debounce guards
        for (String rel : List.of(
                "v3/machine/synthesis/BioResinSynthesizerBlock.java",
                "v3/machine/synthesis/LatexSteelInfuserBlock.java",
                "v3/machine/synthesis/VacuumLatexCondenserBlock.java"
        )) {
            String src = readJava(rel);
            assertTrue(src.contains("SOUND_COOLDOWNS"), rel + " must enforce per-block sound cooldown");
        }
        assertTrue(readJava("v3/fluid/MoltenLatexBlock.java").contains("HURT_SOUND_DEBOUNCE_TICKS"),
                "MoltenLatexBlock must debounce lava sizzle audio");
        assertTrue(readJava("v3/fluid/MoltenLatexFluid.java").contains("tryClaimAmbientSoundSlot"),
                "MoltenLatexFluid must globally debounce ambient pop audio");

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

        // 6. Audit ALL 100 living mob/boss classes (61 legacy + 39 Wave 2) & EVERY playSound call in src/main/java
        List<Path> allJavaFiles;
        try (Stream<Path> walk = Files.walk(javaRoot)) {
            allJavaFiles = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }

        Map<Path, String> srcByPath = new LinkedHashMap<>();
        Map<String, String> superMap = new HashMap<>();
        Map<String, Path> fileByClass = new HashMap<>();
        Map<String, Double> constMap = new HashMap<>();

        for (Path jp : allJavaFiles) {
            String src = Files.readString(jp, StandardCharsets.UTF_8);
            srcByPath.put(jp, src);
            Matcher cm = CLASS_DECL_PATTERN.matcher(src);
            while (cm.find()) {
                String cls = cm.group(1);
                String rawSup = cm.group(2);
                String sup = rawSup == null ? null : stripGenericsAndPackage(rawSup);
                superMap.put(cls, sup);
                fileByClass.put(cls, jp);

                Matcher km = STATIC_NUM_CONST_PATTERN.matcher(src);
                while (km.find()) {
                    String numStr = km.group(2).replace("_", "");
                    constMap.put(cls + "." + km.group(1), Double.parseDouble(numStr));
                }
            }
        }

        List<String> entityViolations = new ArrayList<>();
        int legacyLiving = 0;
        int wave2Living = 0;

        for (Map.Entry<String, Path> e : fileByClass.entrySet()) {
            String cls = e.getKey();
            Path jp = e.getValue();
            if (!isLivingClass(cls, superMap)) {
                continue;
            }
            String src = srcByPath.get(jp);
            if (Pattern.compile("\\babstract\\s+class\\s+" + Pattern.quote(cls) + "\\b").matcher(src).find()) {
                continue;
            }
            String rel = javaRoot.relativize(jp).toString().replace('\\', '/');
            if (rel.startsWith("v3/")) {
                wave2Living++;
            } else {
                legacyLiving++;
            }

            if (!hierarchyHasThrottle(cls, superMap, fileByClass, srcByPath)) {
                entityViolations.add(rel + ": missing LatexSoundThrottle.tryAcquireMobAmbientSlot(this) in hierarchy");
            }
            Double interval = resolveHierarchyNumericMethod(
                    cls, AMBIENT_INTERVAL_PATTERN, superMap, fileByClass, srcByPath, constMap);
            if (interval == null || interval < MIN_ENTITY_AMBIENT_INTERVAL) {
                entityViolations.add(rel + ": getAmbientSoundInterval()=" + interval
                        + " < " + MIN_ENTITY_AMBIENT_INTERVAL);
            }
            Double soundVol = resolveHierarchyNumericMethod(
                    cls, SOUND_VOLUME_PATTERN, superMap, fileByClass, srcByPath, constMap);
            if (soundVol == null || soundVol > MAX_ENTITY_SOUND_VOLUME + 1e-6) {
                entityViolations.add(rel + ": getSoundVolume()=" + soundVol
                        + " > " + MAX_ENTITY_SOUND_VOLUME + "F");
            }
        }

        assertEquals(EXPECTED_LEGACY_LIVING_COUNT, legacyLiving,
                "Expected exact " + EXPECTED_LEGACY_LIVING_COUNT + " legacy living entity classes");
        assertEquals(EXPECTED_WAVE2_LIVING_COUNT, wave2Living,
                "Expected exact " + EXPECTED_WAVE2_LIVING_COUNT + " Wave 2 living entity classes (6 bosses + 33 mobs)");
        assertEquals(EXPECTED_TOTAL_LIVING_COUNT, legacyLiving + wave2Living,
                "Expected exact " + EXPECTED_TOTAL_LIVING_COUNT + " total living entity classes");
        assertEquals(List.of(), entityViolations, "100-entity audio anti-spam & balance violations");

        // 7. Global playSound / playLocalSound call-site volume cap (<= 1.15F) across 100% of Java sources
        List<String> volumeViolations = new ArrayList<>();
        for (Map.Entry<Path, String> entry : srcByPath.entrySet()) {
            String rel = javaRoot.relativize(entry.getKey()).toString().replace('\\', '/');
            String src = entry.getValue();
            Matcher m = PLAY_SOUND_CALL_PATTERN.matcher(src);
            while (m.find()) {
                String fn = m.group(1);
                List<String> args = extractCallArgs(src, m.end() - 1);
                String volArg = selectVolumeArgument(fn, args);
                if (volArg == null || volArg.contains("clampBossVolume")) {
                    continue;
                }
                Matcher fm = FLOAT_IN_EXPR_PATTERN.matcher(volArg);
                while (fm.find()) {
                    double v = Double.parseDouble(fm.group(1));
                    if (v > MAX_PLAYSOUND_CALL_VOLUME + 1e-6) {
                        volumeViolations.add(rel + ": " + fn + " volume " + v + "F > " + MAX_PLAYSOUND_CALL_VOLUME + "F (" + volArg.trim() + ")");
                    }
                }
            }
        }
        assertEquals(List.of(), volumeViolations, "Global playSound volume cap violations (> 1.15F)");
    }

    private static Map<String, Double> computeMaxEventDurationsSeconds(JsonObject soundsJson) throws IOException {
        Map<String, Double> out = new HashMap<>();
        Path soundsDir = assetsRoot.resolve("sounds");
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String ev = entry.getKey();
            double maxDur = 0.0;
            for (JsonElement sEl : entry.getValue().getAsJsonObject().getAsJsonArray("sounds")) {
                String ref = sEl.isJsonObject()
                        ? sEl.getAsJsonObject().get("name").getAsString()
                        : sEl.getAsString();
                if (!ref.startsWith("latexcraft:")) {
                    continue;
                }
                Path ogg = soundsDir.resolve(ref.substring("latexcraft:".length()) + ".ogg");
                if (!Files.isRegularFile(ogg)) {
                    continue;
                }
                byte[] bytes = Files.readAllBytes(ogg);
                long maxGranule = 0L;
                for (int i = 0; i <= bytes.length - 14; i++) {
                    if (bytes[i] == 'O' && bytes[i + 1] == 'g' && bytes[i + 2] == 'g' && bytes[i + 3] == 'S') {
                        long g = 0L;
                        for (int b = 0; b < 8; b++) {
                            g |= ((long) (bytes[i + 6 + b] & 0xFF)) << (b * 8);
                        }
                        if (g != -1L && g > maxGranule) {
                            maxGranule = g;
                        }
                    }
                }
                maxDur = Math.max(maxDur, maxGranule / 44_100.0);
            }
            out.put(ev, maxDur);
        }
        return out;
    }

    private static String stripGenericsAndPackage(String rawType) {
        String s = rawType;
        int lt = s.indexOf('<');
        if (lt >= 0) {
            s = s.substring(0, lt);
        }
        int dot = s.lastIndexOf('.');
        return dot >= 0 ? s.substring(dot + 1) : s;
    }

    private static boolean isLivingClass(String cls, Map<String, String> superMap) {
        String cur = cls;
        Set<String> seen = new HashSet<>();
        while (cur != null && seen.add(cur)) {
            String sup = superMap.get(cur);
            if (sup == null) {
                return false;
            }
            if (LIVING_BASE_CLASSES.contains(sup)) {
                return true;
            }
            cur = sup;
        }
        return false;
    }

    private static boolean hierarchyHasThrottle(
            String cls,
            Map<String, String> superMap,
            Map<String, Path> fileByClass,
            Map<Path, String> srcByPath
    ) {
        String cur = cls;
        Set<String> seen = new HashSet<>();
        while (cur != null && seen.add(cur)) {
            Path p = fileByClass.get(cur);
            if (p != null && srcByPath.get(p).contains("LatexSoundThrottle.tryAcquireMobAmbientSlot")) {
                return true;
            }
            cur = superMap.get(cur);
        }
        return false;
    }

    private static Double resolveHierarchyNumericMethod(
            String cls,
            Pattern methodPattern,
            Map<String, String> superMap,
            Map<String, Path> fileByClass,
            Map<Path, String> srcByPath,
            Map<String, Double> constMap
    ) {
        String cur = cls;
        Set<String> seen = new HashSet<>();
        while (cur != null && seen.add(cur)) {
            Path p = fileByClass.get(cur);
            if (p != null) {
                Matcher mm = methodPattern.matcher(srcByPath.get(p));
                if (mm.find()) {
                    Matcher rm = RETURN_EXPR_PATTERN.matcher(mm.group(1));
                    if (rm.find()) {
                        return resolveNumericExpression(rm.group(1).trim(), cur, superMap, constMap);
                    }
                    return null;
                }
            }
            cur = superMap.get(cur);
        }
        return null;
    }

    private static Double resolveNumericExpression(
            String expr,
            String ownerClass,
            Map<String, String> superMap,
            Map<String, Double> constMap
    ) {
        Matcher lit = LITERAL_NUMBER_PATTERN.matcher(expr);
        if (lit.matches()) {
            return Double.parseDouble(lit.group(1).replace("_", ""));
        }
        if (expr.contains(".")) {
            Double qualified = constMap.get(expr);
            if (qualified != null) {
                return qualified;
            }
        }
        String cur = ownerClass;
        Set<String> seen = new HashSet<>();
        while (cur != null && seen.add(cur)) {
            Double local = constMap.get(cur + "." + expr);
            if (local != null) {
                return local;
            }
            cur = superMap.get(cur);
        }
        return null;
    }

    private static List<String> extractCallArgs(String src, int openParenIndex) {
        List<String> args = new ArrayList<>();
        StringBuilder cur = new StringBuilder();
        int depth = 0;
        for (int i = openParenIndex; i < src.length(); i++) {
            char c = src.charAt(i);
            if (c == '(') {
                if (depth > 0) {
                    cur.append(c);
                }
                depth++;
            } else if (c == ')') {
                depth--;
                if (depth == 0) {
                    args.add(cur.toString().trim());
                    return args;
                }
                cur.append(c);
            } else if (c == ',' && depth == 1) {
                args.add(cur.toString().trim());
                cur.setLength(0);
            } else if (depth >= 1) {
                cur.append(c);
            }
        }
        return args;
    }

    private static String selectVolumeArgument(String fn, List<String> args) {
        int n = args.size();
        if ("playSound".equals(fn)) {
            return switch (n) {
                case 3 -> args.get(1);
                case 5 -> args.get(3);
                case 6 -> args.get(4);
                case 7 -> args.get(5);
                case 8 -> args.get(6);
                default -> null;
            };
        }
        if ("playLocalSound".equals(fn)) {
            return switch (n) {
                case 6 -> args.get(3);
                case 8 -> args.get(5);
                default -> null;
            };
        }
        return null;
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
