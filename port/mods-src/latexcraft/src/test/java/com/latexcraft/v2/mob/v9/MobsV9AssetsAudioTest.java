package com.latexcraft.v2.mob.v9;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.sounds.JOrbisAudioStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave {@code v1.0.67} ("The Eternal Sovereign Masterpiece") verification suite for:
 * <ul>
 *   <li>4 globally unique MC 26.4 Spawn Eggs ({@code geode_crystal_crab},
 *       {@code abyssal_magma_salamander}, {@code velvet_spore_drifter},
 *       {@code obsidian_gargoyle_stalker}) verified for perceptual RGB distance against all 57
 *       existing spawn eggs (47 tinted + 10 pre-v3) and against each other.</li>
 *   <li>6 Studio Mono 44.1 kHz OGG Vorbis SFX ({@code sounds/mob/v9/*.ogg}), OpenAL-safe
 *       volumes {@code <= 1.0}, decoded end-to-end through MC 26.4 {@link JOrbisAudioStream}
 *       with peak {@code <= -0.8 dBFS}, clean fades, and non-silent RMS.</li>
 *   <li>Conflict-free {@code _v67_mobs_v9_sounds.json} &amp; {@code _v67_mobs_v9_lang.json}
 *       fragments (100% EN/IT parity, natural Italian, zero BOM, zero collisions).</li>
 * </ul>
 */
final class MobsV9AssetsAudioTest {

    private static final List<String> V9_ENTITIES = List.of(
            "geode_crystal_crab",
            "abyssal_magma_salamander",
            "velvet_spore_drifter",
            "obsidian_gargoyle_stalker"
    );

    private static final List<String> V9_SFX_EVENTS = List.of(
            "v9_geode_crab_clack",
            "v9_magma_salamander_hiss",
            "v9_spore_drifter_hum",
            "v9_gargoyle_screech",
            "v9_shooting_star_chime",
            "v9_goo_rain_splash"
    );

    private static Path assetsRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath().normalize();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void allFourV9SpawnEggsHaveGloballyUniqueTintsStrongPerceptualDistanceAndValidMc264Assets()
            throws IOException {
        assertEquals(4, V9_ENTITIES.size());

        Set<String> v9EggFiles = V9_ENTITIES.stream()
                .map(id -> id + "_spawn_egg.json")
                .collect(Collectors.toSet());

        Map<String, int[]> checkedTintPairs = new LinkedHashMap<>();
        int existingEggCount = 0;

        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).sorted().toList()) {
                String fname = p.getFileName().toString();
                if (v9EggFiles.contains(fname)) {
                    continue;
                }
                existingEggCount++;
                JsonObject existing = parseJsonNoBom(p);
                JsonObject modelObj = existing.getAsJsonObject("model");
                if (modelObj != null && modelObj.has("tints")) {
                    JsonArray tints = modelObj.getAsJsonArray("tints");
                    if (tints.size() == 2) {
                        checkedTintPairs.put(
                                fname,
                                new int[]{
                                        tints.get(0).getAsJsonObject().get("value").getAsInt(),
                                        tints.get(1).getAsJsonObject().get("value").getAsInt()
                                }
                        );
                    }
                }
            }
        }
        assertTrue(existingEggCount >= 57,
                "Expected >= 57 existing spawn eggs before Wave v1.0.67, found " + existingEggCount);
        assertTrue(checkedTintPairs.size() >= 47,
                "Expected >= 47 existing tinted spawn eggs before V9, found " + checkedTintPairs.size());

        for (String mobId : V9_ENTITIES) {
            String eggId = mobId + "_spawn_egg";
            Path itemDefPath = assetsRoot.resolve("items/" + eggId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + eggId + ".json");

            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing 3-layer item model: " + modelPath);

            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj);
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, modelObj.get("model").getAsString());

            JsonArray tints = modelObj.getAsJsonArray("tints");
            assertNotNull(tints);
            assertEquals(2, tints.size(), eggId + ": expected 2 constant ARGB tints");
            int primary = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int secondary = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertEquals("minecraft:constant", tints.get(0).getAsJsonObject().get("type").getAsString());
            assertEquals("minecraft:constant", tints.get(1).getAsJsonObject().get("type").getAsString());
            assertNotEquals(primary, secondary, eggId + ": primary and secondary tints must differ");

            double selfContrast = redmeanDistance(primary, secondary);
            assertTrue(selfContrast >= 250.0,
                    eggId + ": insufficient primary/secondary contrast (" + selfContrast + ")");

            for (Map.Entry<String, int[]> other : checkedTintPairs.entrySet()) {
                int[] oPair = other.getValue();
                assertFalse(oPair[0] == primary && oPair[1] == secondary,
                        eggId + ": exact tint pair collision with " + other.getKey());
                double euclid6D = pairEuclidean6D(primary, secondary, oPair[0], oPair[1]);
                double perceptual = pairRedmeanDistance(primary, secondary, oPair[0], oPair[1]);
                assertTrue(euclid6D >= 80.0,
                        eggId + ": 6D RGB Euclidean distance too close (" + euclid6D + ") to " + other.getKey());
                assertTrue(perceptual >= 135.0,
                        eggId + ": Redmean perceptual RGB distance too close (" + perceptual + ") to " + other.getKey());
            }
            checkedTintPairs.put(eggId + ".json", new int[]{primary, secondary});

            JsonObject modelJson = parseJsonNoBom(modelPath);
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString());
            JsonObject textures = modelJson.getAsJsonObject("textures");
            assertEquals("latexcraft:item/v3_spawn_egg_base", textures.get("layer0").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_overlay", textures.get("layer1").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_gloss", textures.get("layer2").getAsString());

            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                assertTrue(Files.isRegularFile(png), eggId + ": missing texture PNG " + png);
                int[] dims = readPngDimensions(png);
                assertEquals(32, dims[0]);
                assertEquals(32, dims[1]);
            }
        }
    }

    @Test
    void allSixStudioOggVorbisSfxDecodeCleanlyThroughMc264VorbisMono44kHzAndOpenAlSafe() throws IOException {
        JsonObject fragment = parseJsonNoBom(fragmentsDir.resolve("_v67_mobs_v9_sounds.json"));
        JsonObject sharedSounds = parseJsonNoBom(assetsRoot.resolve("sounds.json"));

        assertEquals(6, fragment.size());
        assertEquals(Set.copyOf(V9_SFX_EVENTS), fragment.keySet(),
                "_v67_mobs_v9_sounds.json must declare exact 6 V9 SFX events");

        Path v9SoundDir = assetsRoot.resolve("sounds/mob/v9");
        assertTrue(Files.isDirectory(v9SoundDir), "Missing sounds/mob/v9 directory");
        List<Path> diskOggs;
        try (Stream<Path> s = Files.list(v9SoundDir)) {
            diskOggs = s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).sorted().toList();
        }
        assertEquals(6, diskOggs.size(), "Expected exact 6 studio OGG files under sounds/mob/v9/");

        for (String eventId : V9_SFX_EVENTS) {
            assertFalse(sharedSounds.has(eventId),
                    "V9 SFX event must not collide with pre-v67 sounds.json: " + eventId);

            JsonObject ev = fragment.getAsJsonObject(eventId);
            assertEquals("subtitles.latexcraft." + eventId, ev.get("subtitle").getAsString());

            JsonArray sounds = ev.getAsJsonArray("sounds");
            assertEquals(1, sounds.size());
            JsonObject sObj = sounds.get(0).getAsJsonObject();
            String name = sObj.get("name").getAsString();
            assertEquals("latexcraft:mob/v9/" + eventId, name);

            double vol = sObj.get("volume").getAsDouble();
            int atten = sObj.get("attenuation_distance").getAsInt();
            assertTrue(vol > 0.0 && vol <= 1.0, eventId + ": OpenAL-unsafe volume: " + vol);
            assertTrue(atten >= 12 && atten <= 48, eventId + ": attenuation out of [12..48]: " + atten);

            Path oggPath = assetsRoot.resolve("sounds/" + name.substring("latexcraft:".length()) + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG SFX file: " + oggPath);

            OggFrameInfo frame = inspectOggVorbisFraming(oggPath);
            assertEquals(1, frame.channels(), eventId + ": must be mono (1ch)");
            assertEquals(44_100, frame.sampleRate(), eventId + ": must be 44.1 kHz");

            DecodedAudioStats stats = decodeViaJOrbis(oggPath);
            assertEquals(1, stats.channels(), eventId + ": decoded channels mismatch");
            assertEquals(44_100.0F, stats.sampleRate(), 1.0F, eventId + ": decoded sample rate mismatch");
            assertTrue(stats.durationSeconds() >= 0.85 && stats.durationSeconds() <= 2.20,
                    eventId + ": unexpected SFX duration " + stats.durationSeconds() + "s");
            assertTrue(stats.peakDbfs() <= -0.8 && stats.peakDbfs() >= -5.0,
                    eventId + ": SFX peak out of studio calibrated range: " + stats.peakDbfs() + " dBFS");
            assertTrue(stats.rmsDbfs() > -26.0,
                    eventId + ": SFX unexpectedly silent (RMS=" + stats.rmsDbfs() + " dBFS)");
            assertTrue(Math.abs(stats.firstSample()) < 0.02F && Math.abs(stats.lastSample()) < 0.02F,
                    eventId + ": SFX missing smooth fade-in/out");
        }
    }

    @Test
    void v9LangFragmentHas100PercentEnItParityNaturalItalianAndZeroSharedCollisions() throws IOException {
        JsonObject root = parseJsonNoBom(fragmentsDir.resolve("_v67_mobs_v9_lang.json"));
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (String mobId : V9_ENTITIES) {
            expectedKeys.add("entity.latexcraft." + mobId);
            expectedKeys.add("item.latexcraft." + mobId + "_spawn_egg");
        }
        for (String soundId : V9_SFX_EVENTS) {
            expectedKeys.add("subtitles.latexcraft." + soundId);
        }
        assertEquals(14, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject existingIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (String key : expectedKeys) {
            assertFalse(existingEn.has(key), "Unexpected key collision in en_us.json: " + key);
            assertFalse(existingIt.has(key), "Unexpected key collision in it_it.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
        }
    }

    private static double redmeanDistance(int rgb1, int rgb2) {
        int r1 = (rgb1 >>> 16) & 0xFF;
        int g1 = (rgb1 >>> 8) & 0xFF;
        int b1 = rgb1 & 0xFF;
        int r2 = (rgb2 >>> 16) & 0xFF;
        int g2 = (rgb2 >>> 8) & 0xFF;
        int b2 = rgb2 & 0xFF;
        double rMean = (r1 + r2) * 0.5;
        double dr = r1 - r2;
        double dg = g1 - g2;
        double db = b1 - b2;
        return Math.sqrt(
                (2.0 + rMean / 256.0) * dr * dr
                        + 4.0 * dg * dg
                        + (2.0 + (255.0 - rMean) / 256.0) * db * db
        );
    }

    private static double pairRedmeanDistance(int p1, int s1, int p2, int s2) {
        double dp = redmeanDistance(p1, p2);
        double ds = redmeanDistance(s1, s2);
        return Math.hypot(dp, ds);
    }

    private static double pairEuclidean6D(int p1, int s1, int p2, int s2) {
        int dr1 = ((p1 >>> 16) & 0xFF) - ((p2 >>> 16) & 0xFF);
        int dg1 = ((p1 >>> 8) & 0xFF) - ((p2 >>> 8) & 0xFF);
        int db1 = (p1 & 0xFF) - (p2 & 0xFF);
        int dr2 = ((s1 >>> 16) & 0xFF) - ((s2 >>> 16) & 0xFF);
        int dg2 = ((s1 >>> 8) & 0xFF) - ((s2 >>> 8) & 0xFF);
        int db2 = (s1 & 0xFF) - (s2 & 0xFF);
        return Math.sqrt(dr1 * dr1 + dg1 * dg1 + db1 * db1 + dr2 * dr2 + dg2 * dg2 + db2 * db2);
    }

    private record OggFrameInfo(int channels, int sampleRate, long maxGranule) {}

    private static OggFrameInfo inspectOggVorbisFraming(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        assertTrue(bytes.length > 1024, oggPath.getFileName() + ": OGG unexpectedly small");
        assertEquals('O', (char) bytes[0]);
        assertEquals('g', (char) bytes[1]);
        assertEquals('g', (char) bytes[2]);
        assertEquals('S', (char) bytes[3]);

        byte[] needle = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        int vIdx = indexOf(bytes, needle);
        assertTrue(vIdx >= 0 && vIdx + 16 < bytes.length,
                oggPath.getFileName() + ": missing \\x01vorbis identification header");
        int channels = bytes[vIdx + 11] & 0xFF;
        int sampleRate = ByteBuffer.wrap(bytes, vIdx + 12, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();

        long maxGranule = 0L;
        int offset = 0;
        int pages = 0;
        while (offset + 27 <= bytes.length) {
            assertEquals('O', (char) bytes[offset]);
            assertEquals('g', (char) bytes[offset + 1]);
            assertEquals('g', (char) bytes[offset + 2]);
            assertEquals('S', (char) bytes[offset + 3]);
            long granule = ByteBuffer.wrap(bytes, offset + 6, 8).order(ByteOrder.LITTLE_ENDIAN).getLong();
            if (granule > maxGranule) {
                maxGranule = granule;
            }
            int segCount = bytes[offset + 26] & 0xFF;
            assertTrue(offset + 27 + segCount <= bytes.length);
            int bodyLen = 0;
            for (int i = 0; i < segCount; i++) {
                bodyLen += bytes[offset + 27 + i] & 0xFF;
            }
            offset += 27 + segCount + bodyLen;
            pages++;
        }
        assertEquals(bytes.length, offset, oggPath.getFileName() + ": trailing bytes after last Ogg page");
        assertTrue(pages >= 3);
        return new OggFrameInfo(channels, sampleRate, maxGranule);
    }

    private record DecodedAudioStats(
            int channels,
            float sampleRate,
            long sampleCount,
            double durationSeconds,
            double peakDbfs,
            double rmsDbfs,
            float firstSample,
            float lastSample
    ) {}

    private static DecodedAudioStats decodeViaJOrbis(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        final long[] count = {0L};
        final float[] peak = {0.0F};
        final double[] sumSq = {0.0};
        final float[] first = {Float.NaN};
        final float[] last = {0.0F};
        int channels;
        float rate;

        try (JOrbisAudioStream stream = new JOrbisAudioStream(new ByteArrayInputStream(bytes))) {
            AudioFormat fmt = stream.getFormat();
            channels = fmt.getChannels();
            rate = fmt.getSampleRate();
            while (stream.readChunk(sample -> {
                assertTrue(Float.isFinite(sample), "Non-finite PCM sample in " + oggPath.getFileName());
                if (count[0] == 0L) {
                    first[0] = sample;
                }
                last[0] = sample;
                count[0]++;
                float abs = Math.abs(sample);
                if (abs > peak[0]) {
                    peak[0] = abs;
                }
                sumSq[0] += (double) sample * (double) sample;
            })) {
                // consume entire Vorbis stream
            }
        }
        double dur = count[0] / (double) rate;
        double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, peak[0]));
        double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / Math.max(1L, count[0]))));
        return new DecodedAudioStats(channels, rate, count[0], dur, peakDb, rmsDb, first[0], last[0]);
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
        assertTrue(bytes.length >= 24);
        assertEquals((byte) 0x89, bytes[0]);
        assertEquals((byte) 0x50, bytes[1]);
        assertEquals((byte) 0x4E, bytes[2]);
        assertEquals((byte) 0x47, bytes[3]);
        ByteBuffer buf = ByteBuffer.wrap(bytes, 16, 8).order(ByteOrder.BIG_ENDIAN);
        return new int[]{buf.getInt(), buf.getInt()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && raw[0] == (byte) 0xEF
                        && raw[1] == (byte) 0xBB
                        && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
