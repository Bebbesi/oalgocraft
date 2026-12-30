package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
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
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track E V3 item assets and custom studio OGG Vorbis SFX:
 * <ul>
 *   <li>All 15 Track E spawn egg MC 26.4 item definitions, constant tints, models, and PNG layers</li>
 *   <li>All 4 boss trophy 32x32 textures, MC 26.4 item definitions, and item models</li>
 *   <li>All 12 custom mono 44.1 kHz OGG Vorbis SFX files ({@code OggS}, Vorbis ID header, non-zero duration)
 *       and {@code _fragments/_tracke_sounds.json} calibration</li>
 * </ul>
 */
class TrackEV3AssetsAudioTest {

    private static final List<String> REGULAR_MOBS = List.of(
            "latex_manta_ray",
            "goo_jellyfish",
            "obsidian_eel_serpent",
            "pearlescent_nautilus",
            "stalactite_lurker",
            "crystal_golem_crawler",
            "cavern_spore_stalker",
            "basalt_burrower",
            "latex_tendril_horror",
            "velvet_lasher_polyp",
            "abyssal_kraken_spawn"
    );

    private static final List<String> BOSS_MOBS = List.of(
            "abyssal_tentacle_sovereign",
            "cavern_brood_mother",
            "chrome_architect_warden",
            "crimson_seraph_hydra"
    );

    private static final List<String> BOSS_TROPHIES = List.of(
            "sovereign_abyssal_crown",
            "broodmother_crystal_heart",
            "architect_prime_core",
            "crimson_seraph_halo"
    );

    private static final List<String> EXPECTED_SOUND_EVENTS = List.of(
            "v3_aquatic_glide_bubble",
            "v3_tentacle_whip_slither",
            "v3_cave_lurker_screech",
            "v3_sovereign_roar",
            "v3_broodmother_roar",
            "v3_warden_roar",
            "v3_hydra_roar",
            "v3_sovereign_phase_transition",
            "v3_broodmother_phase_transition",
            "v3_warden_phase_transition",
            "v3_hydra_phase_transition",
            "v3_boss_defeat_fanfare"
    );

    private static Path assetsRoot;
    private static Path testFragmentsDir;

    @BeforeAll
    static void locateAssetsRoot() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        testFragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void all15SpawnEggsHaveValidMc264ItemDefsDistinctTintsModelsAndResolvedTextures() throws IOException {
        List<String> allMobs = Stream.concat(REGULAR_MOBS.stream(), BOSS_MOBS.stream()).toList();
        assertEquals(15, allMobs.size(), "Expected exact 15 Track E mob/boss species");

        Set<String> bossSet = Set.copyOf(BOSS_MOBS);
        Set<String> seenTintPairs = new HashSet<>();

        for (String mobId : allMobs) {
            String eggId = mobId + "_spawn_egg";
            Path itemDefPath = assetsRoot.resolve("items/" + eggId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + eggId + ".json");

            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing item model: " + modelPath);

            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj, eggId + ": missing 'model' object");
            assertEquals("minecraft:model", modelObj.get("type").getAsString(), eggId + ": invalid model type");
            assertEquals("latexcraft:item/" + eggId, modelObj.get("model").getAsString(), eggId + ": model ref mismatch");

            JsonArray tints = modelObj.getAsJsonArray("tints");
            assertNotNull(tints, eggId + ": missing primary/secondary tints array");
            assertEquals(2, tints.size(), eggId + ": expected 2 constant tints (primary + secondary)");

            JsonObject t0 = tints.get(0).getAsJsonObject();
            JsonObject t1 = tints.get(1).getAsJsonObject();
            assertEquals("minecraft:constant", t0.get("type").getAsString(), eggId + ": tint[0] must be minecraft:constant");
            assertEquals("minecraft:constant", t1.get("type").getAsString(), eggId + ": tint[1] must be minecraft:constant");
            int primary = t0.get("value").getAsInt();
            int secondary = t1.get("value").getAsInt();
            assertNotEquals(primary, secondary, eggId + ": primary and secondary tints must differ");
            assertTrue(seenTintPairs.add(primary + ":" + secondary),
                    eggId + ": duplicate spawn egg tint pair across Track E mobs");

            JsonObject modelJson = parseJsonNoBom(modelPath);
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString(),
                    eggId + ": MC 26.4 spawn egg model must use minecraft:item/generated (template_spawn_egg was removed)");
            JsonObject textures = modelJson.getAsJsonObject("textures");
            assertNotNull(textures, eggId + ": missing textures object");
            assertTrue(textures.has("layer0") && textures.has("layer1"),
                    eggId + ": spawn egg model must declare layer0 and layer1 for primary/secondary tinting");

            String expectedPrefix = bossSet.contains(mobId)
                    ? "latexcraft:item/v3_boss_spawn_egg_"
                    : "latexcraft:item/v3_spawn_egg_";
            assertTrue(textures.get("layer0").getAsString().startsWith(expectedPrefix),
                    eggId + ": unexpected layer0 texture prefix: " + textures.get("layer0").getAsString());

            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:"), eggId + ": expected latexcraft texture, got " + ref);
                Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                assertTrue(Files.isRegularFile(png), eggId + ": missing texture PNG " + png);
                int[] dims = readPngDimensions(png);
                assertEquals(32, dims[0], eggId + ": expected 32px width on " + png.getFileName());
                assertEquals(32, dims[1], eggId + ": expected 32px height on " + png.getFileName());
            }
        }
    }

    @Test
    void all4BossTrophiesHave32x32TexturesAndValidMc264ItemDefsAndModels() throws IOException {
        assertEquals(4, BOSS_TROPHIES.size());
        for (String trophyId : BOSS_TROPHIES) {
            Path itemDefPath = assetsRoot.resolve("items/" + trophyId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + trophyId + ".json");
            Path pngPath = assetsRoot.resolve("textures/item/" + trophyId + ".png");

            assertTrue(Files.isRegularFile(itemDefPath), "Missing boss trophy item def: " + itemDefPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing boss trophy model: " + modelPath);
            assertTrue(Files.isRegularFile(pngPath), "Missing boss trophy texture: " + pngPath);

            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString(), trophyId + ": bad item model type");
            assertEquals("latexcraft:item/" + trophyId, modelObj.get("model").getAsString(),
                    trophyId + ": item def model target mismatch");

            JsonObject modelJson = parseJsonNoBom(modelPath);
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString(),
                    trophyId + ": expected minecraft:item/generated parent");
            assertEquals("latexcraft:item/" + trophyId,
                    modelJson.getAsJsonObject("textures").get("layer0").getAsString(),
                    trophyId + ": layer0 texture ref mismatch");

            byte[] pngBytes = Files.readAllBytes(pngPath);
            assertTrue(pngBytes.length >= 256, trophyId + ": trophy PNG unexpectedly tiny (" + pngBytes.length + " B)");
            int[] dims = readPngDimensions(pngPath);
            assertEquals(32, dims[0], trophyId + ": boss trophy texture must be 32x32 (width=" + dims[0] + ")");
            assertEquals(32, dims[1], trophyId + ": boss trophy texture must be 32x32 (height=" + dims[1] + ")");
        }
    }

    @Test
    void all12TrackEOggVorbisFilesAndSoundsFragmentHaveValidHeadersMono44kHzAndNonZeroDuration() throws IOException {
        Path fragPath = testFragmentsDir.resolve("_tracke_sounds.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing Track E sounds fragment: " + fragPath);
        JsonObject fragment = parseJsonNoBom(fragPath);

        assertEquals(12, fragment.size(), "Expected exact 12 sound events in _tracke_sounds.json");
        assertEquals(Set.copyOf(EXPECTED_SOUND_EVENTS), fragment.keySet(),
                "Sound events in _tracke_sounds.json must match canonical Track E event list");

        Path v3SoundDir = assetsRoot.resolve("sounds/mob/v3");
        assertTrue(Files.isDirectory(v3SoundDir), "Missing Track E sound directory: " + v3SoundDir);
        List<Path> oggFiles;
        try (Stream<Path> s = Files.list(v3SoundDir)) {
            oggFiles = s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).sorted().toList();
        }
        assertEquals(12, oggFiles.size(), "Expected exact 12 OGG files in sounds/mob/v3/");

        Set<Path> referencedOggs = new HashSet<>();
        for (String eventId : EXPECTED_SOUND_EVENTS) {
            JsonObject ev = fragment.getAsJsonObject(eventId);
            assertEquals("subtitles.latexcraft." + eventId, ev.get("subtitle").getAsString(),
                    eventId + ": subtitle key mismatch");

            JsonArray sounds = ev.getAsJsonArray("sounds");
            assertNotNull(sounds);
            assertFalse(sounds.isEmpty(), eventId + ": empty sounds array");

            for (JsonElement el : sounds) {
                JsonObject sObj = el.getAsJsonObject();
                String name = sObj.get("name").getAsString();
                assertTrue(name.startsWith("latexcraft:mob/v3/"),
                        eventId + ": sound ref must live under latexcraft:mob/v3/: " + name);

                double volume = sObj.get("volume").getAsDouble();
                int atten = sObj.get("attenuation_distance").getAsInt();
                assertTrue(volume > 0.0 && volume <= 1.0, eventId + ": invalid volume " + volume);
                assertTrue(atten >= 12 && atten <= 32, eventId + ": invalid attenuation_distance " + atten);
                if (eventId.contains("roar") || eventId.contains("phase_transition") || eventId.contains("defeat")) {
                    assertTrue(atten >= 24 && atten <= 32,
                            eventId + ": boss SFX attenuation_distance must be in [24, 32], got " + atten);
                }

                Path oggPath = assetsRoot.resolve("sounds/" + name.substring("latexcraft:".length()) + ".ogg");
                assertTrue(Files.isRegularFile(oggPath), eventId + ": missing referenced OGG file " + oggPath);
                referencedOggs.add(oggPath.normalize());

                OggVorbisInfo info = inspectOggVorbis(oggPath);
                assertEquals(1, info.channels(), oggPath.getFileName() + ": expected mono (1 channel)");
                assertEquals(44100, info.sampleRate(), oggPath.getFileName() + ": expected 44100 Hz");
                assertTrue(info.totalSamples() > 0, oggPath.getFileName() + ": zero Ogg granule samples");
                double durSec = info.durationSeconds();
                assertTrue(durSec >= 0.8 && durSec <= 5.0,
                        oggPath.getFileName() + ": unexpected duration " + durSec + "s (expected [0.8, 5.0]s)");
            }
        }
        assertEquals(12, referencedOggs.size(), "All 12 OGG files must be uniquely referenced by _tracke_sounds.json");
    }

    private record OggVorbisInfo(int channels, int sampleRate, long totalSamples) {
        double durationSeconds() {
            return totalSamples / (double) sampleRate;
        }
    }

    private static OggVorbisInfo inspectOggVorbis(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        assertTrue(bytes.length > 1024, oggPath.getFileName() + ": OGG file unexpectedly small (" + bytes.length + " B)");
        assertEquals('O', (char) bytes[0], oggPath.getFileName() + ": missing OggS[0]");
        assertEquals('g', (char) bytes[1], oggPath.getFileName() + ": missing OggS[1]");
        assertEquals('g', (char) bytes[2], oggPath.getFileName() + ": missing OggS[2]");
        assertEquals('S', (char) bytes[3], oggPath.getFileName() + ": missing OggS[3]");

        // Locate Vorbis identification header ("\x01vorbis")
        byte[] needle = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        int vorbisIdx = indexOf(bytes, needle);
        assertTrue(vorbisIdx >= 0 && vorbisIdx + 16 < bytes.length,
                oggPath.getFileName() + ": missing \\x01vorbis identification header");
        int channels = bytes[vorbisIdx + 11] & 0xFF;
        int sampleRate = ByteBuffer.wrap(bytes, vorbisIdx + 12, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();

        // Walk OggS page framing to extract the final non-negative granule position (exact Vorbis PCM sample count)
        long maxGranule = 0L;
        int offset = 0;
        int pageCount = 0;
        while (offset + 27 <= bytes.length) {
            assertEquals('O', (char) bytes[offset], oggPath.getFileName() + ": broken OggS framing at " + offset);
            assertEquals('g', (char) bytes[offset + 1]);
            assertEquals('g', (char) bytes[offset + 2]);
            assertEquals('S', (char) bytes[offset + 3]);

            long granule = ByteBuffer.wrap(bytes, offset + 6, 8).order(ByteOrder.LITTLE_ENDIAN).getLong();
            if (granule > maxGranule) {
                maxGranule = granule;
            }
            int segCount = bytes[offset + 26] & 0xFF;
            assertTrue(offset + 27 + segCount <= bytes.length, oggPath.getFileName() + ": truncated segment table");
            int bodyLen = 0;
            for (int i = 0; i < segCount; i++) {
                bodyLen += bytes[offset + 27 + i] & 0xFF;
            }
            offset += 27 + segCount + bodyLen;
            pageCount++;
        }
        assertEquals(bytes.length, offset, oggPath.getFileName() + ": trailing garbage after last Ogg page");
        assertTrue(pageCount >= 3, oggPath.getFileName() + ": expected >=3 Ogg pages (headers + audio)");

        return new OggVorbisInfo(channels, sampleRate, maxGranule);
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

    private static int[] readPngDimensions(Path pngPath) throws IOException {
        byte[] bytes = Files.readAllBytes(pngPath);
        assertTrue(bytes.length >= 24, "PNG file too short: " + pngPath);
        assertEquals((byte) 0x89, bytes[0], "Bad PNG magic[0] in " + pngPath);
        assertEquals((byte) 0x50, bytes[1], "Bad PNG magic[1] in " + pngPath);
        assertEquals((byte) 0x4E, bytes[2], "Bad PNG magic[2] in " + pngPath);
        assertEquals((byte) 0x47, bytes[3], "Bad PNG magic[3] in " + pngPath);
        ByteBuffer buf = ByteBuffer.wrap(bytes, 16, 8).order(ByteOrder.BIG_ENDIAN);
        return new int[]{buf.getInt(), buf.getInt()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
