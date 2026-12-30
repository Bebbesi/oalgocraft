package com.latexcraft.v2.audio;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.sounds.JOrbisAudioStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.62 Track L:
 * 4 Original Looping Ambient &amp; Boss Dimension Music Tracks.
 *
 * <p>Decodes every {@code .ogg} file end-to-end through Minecraft 26.4's real
 * {@link JOrbisAudioStream} Vorbis engine to verify:
 * <ul>
 *   <li>Valid {@code OggS} + {@code \x01vorbis} headers at {@code 44,100 Hz} (1ch mono for
 *       {@code SoundscapeIntegrityTest} parity).</li>
 *   <li>Exact decoded duration {@code >= 40.0s} (target {@code 45–60s}).</li>
 *   <li>Decoded PCM peak strictly {@code <= -4.0 dBFS} (mastered to {@code -6.0 dBFS}, zero
 *       clipping) and non-silent RMS energy.</li>
 *   <li>Clean cross-faded loop seam ({@code |last - first| < 0.05}).</li>
 *   <li>Complete {@code _v62_music_sounds.json} ({@code "stream": true}), {@code 10/10} biome
 *       mapping in {@code _v62_biome_music.json}, and {@code 100%} EN/IT parity in
 *       {@code _v62_music_lang.json}.</li>
 * </ul>
 */
class DimensionMusicTracksTest {

    private static final byte[] VORBIS_IDENT_MAGIC = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};

    private static final List<String> EXPECTED_4_TRACKS = List.of(
            "music_velvet_twilight",
            "music_abyssal_depths",
            "music_obsidian_citadel",
            "music_boss_sovereigns"
    );

    private static Path moduleRoot;
    private static Path musicDir;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Failed to locate latexcraft module root");
        moduleRoot = cursor;
        musicDir = moduleRoot.resolve("src/main/resources/assets/latexcraft/sounds/music");
        fragmentsDir = moduleRoot.resolve("src/test/resources/_fragments");
    }

    @Test
    void allFourMusicTracksDecodeCleanlyThroughMc264VorbisWith44100HzDurationGe40sAndPeakLeMinus4Dbfs()
            throws IOException {
        for (String trackId : EXPECTED_4_TRACKS) {
            Path oggPath = musicDir.resolve(trackId + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing dimension music track: " + oggPath);

            byte[] bytes = Files.readAllBytes(oggPath);
            assertTrue(bytes.length > 100_000, "Music OGG unexpectedly small (" + bytes.length + " B): " + trackId);
            assertEquals('O', (char) bytes[0], "Missing OggS magic[0]: " + trackId);
            assertEquals('g', (char) bytes[1], "Missing OggS magic[1]: " + trackId);
            assertEquals('g', (char) bytes[2], "Missing OggS magic[2]: " + trackId);
            assertEquals('S', (char) bytes[3], "Missing OggS magic[3]: " + trackId);

            int vIdx = indexOf(bytes, VORBIS_IDENT_MAGIC);
            assertTrue(vIdx >= 0 && vIdx + 16 <= bytes.length, "Missing Vorbis ident header: " + trackId);
            ByteBuffer ident = ByteBuffer.wrap(bytes, vIdx + 7, 9).order(ByteOrder.LITTLE_ENDIAN);
            assertEquals(0, ident.getInt(), "Unsupported Vorbis version: " + trackId);
            int headerChannels = Byte.toUnsignedInt(ident.get());
            int headerSampleRate = ident.getInt();
            assertEquals(1, headerChannels, "Expected mono 1ch Vorbis for SoundscapeIntegrityTest parity: " + trackId);
            assertEquals(44_100, headerSampleRate, "Expected 44.1 kHz studio sample rate: " + trackId);

            // Decode every PCM sample via MC 26.4's own pure-Java JOrbisAudioStream!
            final long[] sampleCount = {0L};
            final float[] peak = {0.0F};
            final double[] sumSq = {0.0};
            final float[] firstSample = {Float.NaN};
            final float[] lastSample = {0.0F};

            try (JOrbisAudioStream stream = new JOrbisAudioStream(new ByteArrayInputStream(bytes))) {
                AudioFormat format = stream.getFormat();
                assertEquals(44_100.0F, format.getSampleRate(), 1.0F, "Decoded sample rate mismatch: " + trackId);
                assertEquals(1, format.getChannels(), "Decoded channel count mismatch: " + trackId);

                while (stream.readChunk(sample -> {
                    assertTrue(Float.isFinite(sample), "Non-finite PCM sample in " + trackId);
                    if (sampleCount[0] == 0L) {
                        firstSample[0] = sample;
                    }
                    lastSample[0] = sample;
                    sampleCount[0]++;
                    float abs = Math.abs(sample);
                    if (abs > peak[0]) {
                        peak[0] = abs;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                })) {
                    // stream reads until EOF
                }
            }

            double durationSec = (double) sampleCount[0] / 44_100.0;
            double peakDbfs = 20.0 * Math.log10(Math.max(1.0e-9, peak[0]));
            double rmsDbfs = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / Math.max(1L, sampleCount[0]))));
            float loopSeamDiff = Math.abs(lastSample[0] - firstSample[0]);

            assertTrue(durationSec >= 40.0 && durationSec <= 62.0,
                    trackId + ": expected duration in [40..62]s, got " + durationSec + "s");
            assertTrue(peakDbfs <= -4.0,
                    trackId + ": decoded peak " + peakDbfs + " dBFS exceeds -4.0 dBFS ceiling");
            assertTrue(peakDbfs >= -8.5,
                    trackId + ": decoded peak unexpectedly quiet: " + peakDbfs + " dBFS");
            assertTrue(rmsDbfs > -32.0,
                    trackId + ": track appears mostly silent (RMS=" + rmsDbfs + " dBFS)");
            assertTrue(loopSeamDiff < 0.05F,
                    trackId + ": audible loop-seam discontinuity (" + loopSeamDiff + ")");
        }
    }

    @Test
    void musicSoundFragmentDeclaresStreamTrueAndMatchesAllFourOggFiles() throws IOException {
        JsonObject sounds = parseNoBom(fragmentsDir.resolve("_v62_music_sounds.json"));
        assertEquals(Set.copyOf(EXPECTED_4_TRACKS), sounds.keySet(),
                "_v62_music_sounds.json must declare all 4 exact music sound events");

        for (String trackId : EXPECTED_4_TRACKS) {
            JsonObject entry = sounds.getAsJsonObject(trackId);
            assertEquals("subtitles.latexcraft." + trackId, entry.get("subtitle").getAsString());

            JsonArray arr = entry.getAsJsonArray("sounds");
            assertEquals(1, arr.size(), "Expected 1 streaming sound entry for " + trackId);
            JsonObject sObj = arr.get(0).getAsJsonObject();
            assertEquals("latexcraft:music/" + trackId, sObj.get("name").getAsString());
            assertTrue(sObj.has("stream") && sObj.get("stream").getAsBoolean(),
                    "Music sound event must set \"stream\": true: " + trackId);
            double vol = sObj.get("volume").getAsDouble();
            assertTrue(vol > 0.0 && vol <= 1.0, "Out-of-bounds volume for " + trackId + ": " + vol);
        }
    }

    @Test
    void biomeMusicFragmentCoversAllTenDimensionBiomesAndAllFourBossesCleanly() throws IOException {
        JsonObject cfg = parseNoBom(fragmentsDir.resolve("_v62_biome_music.json"));
        Set<String> validMusicRefs = new HashSet<>();
        for (String t : EXPECTED_4_TRACKS) {
            validMusicRefs.add("latexcraft:" + t);
        }

        // Verify dimension default
        JsonObject dimDef = cfg.getAsJsonObject("dimension_default")
                .getAsJsonObject("minecraft:audio/background_music")
                .getAsJsonObject("default");
        assertTrue(validMusicRefs.contains(dimDef.get("sound").getAsString()));

        // Verify exact 10/10 Latex Dimension biome coverage
        JsonObject biomes = cfg.getAsJsonObject("biomes");
        Set<String> expectedBiomes = new HashSet<>();
        for (String b : ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS) {
            expectedBiomes.add("latexcraft:" + b);
        }
        assertEquals(10, expectedBiomes.size());
        assertEquals(expectedBiomes, biomes.keySet(),
                "_v62_biome_music.json must cover all 10 Latex Dimension biomes 1:1");

        Set<String> usedAmbientTracks = new HashSet<>();
        for (Map.Entry<String, JsonElement> e : biomes.entrySet()) {
            JsonObject def = e.getValue().getAsJsonObject()
                    .getAsJsonObject("minecraft:audio/background_music")
                    .getAsJsonObject("default");
            String soundRef = def.get("sound").getAsString();
            assertTrue(validMusicRefs.contains(soundRef), "Unknown music track on " + e.getKey() + ": " + soundRef);
            assertFalse("latexcraft:music_boss_sovereigns".equals(soundRef),
                    "Boss music must not be assigned as peaceful ambient biome music: " + e.getKey());
            int minDelay = def.get("min_delay").getAsInt();
            int maxDelay = def.get("max_delay").getAsInt();
            assertTrue(minDelay > 0 && maxDelay >= minDelay, "Invalid music delay bounds on " + e.getKey());
            usedAmbientTracks.add(soundRef);
        }
        assertEquals(3, usedAmbientTracks.size(), "All 3 ambient dimension music tracks must be actively mapped");

        // Verify boss music mapping covers all 4 bosses
        JsonObject bossMusic = cfg.getAsJsonObject("boss_music");
        assertEquals("latexcraft:music_boss_sovereigns", bossMusic.get("sound").getAsString());
        Set<String> mappedBosses = new HashSet<>();
        for (JsonElement el : bossMusic.getAsJsonArray("bosses")) {
            mappedBosses.add(el.getAsString());
        }
        Set<String> expectedBosses = new HashSet<>();
        for (String b : ModBossTrophiesV3.BOSS_ENTITY_IDS) {
            expectedBosses.add("latexcraft:" + b);
        }
        assertEquals(expectedBosses, mappedBosses, "Boss music mapping must cover all 4 Track E bosses");
    }

    @Test
    void musicLangFragmentHasFullEnItParityAndZeroBom() throws IOException {
        JsonObject lang = parseNoBom(fragmentsDir.resolve("_v62_music_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "EN/IT music lang parity mismatch");

        for (String trackId : EXPECTED_4_TRACKS) {
            String subKey = "subtitles.latexcraft." + trackId;
            String titleKey = "music.latexcraft." + trackId;
            assertTrue(en.has(subKey) && !en.get(subKey).getAsString().isBlank());
            assertTrue(it.has(subKey) && !it.get(subKey).getAsString().isBlank());
            assertTrue(en.has(titleKey) && !en.get(titleKey).getAsString().isBlank());
            assertTrue(it.has(titleKey) && !it.get(titleKey).getAsString().isBlank());
        }
    }

    private static int indexOf(byte[] haystack, byte[] needle) {
        outer:
        for (int i = 0; i <= haystack.length - needle.length; i++) {
            for (int j = 0; j < needle.length; j++) {
                if (haystack[i + j] != needle[j]) {
                    continue outer;
                }
            }
            return i;
        }
        return -1;
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON fragment: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
