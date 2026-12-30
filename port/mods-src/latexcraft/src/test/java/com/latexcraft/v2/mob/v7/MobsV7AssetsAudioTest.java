package com.latexcraft.v2.mob.v7;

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
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave {@code v1.0.65} verification suite for the 6 V7 Latex Dimension creatures'
 * spawn egg assets, 8 Studio Mono 44.1 kHz OGG Vorbis SFX, and conflict-free sound/lang fragments:
 * <ul>
 *   <li>6 globally unique MC 26.4 spawn egg item defs ({@code items/*_spawn_egg.json}) &amp;
 *       3-layer glossy models ({@code models/item/*_spawn_egg.json}).</li>
 *   <li>8 Studio Mono 44.1 kHz OGG Vorbis SFX ({@code sounds/mob/v7/*.ogg}) +
 *       {@code _v65_mobs_v7_sounds.json} (OpenAL-safe volumes {@code <= 1.0}).</li>
 *   <li>{@code _v65_mobs_v7_lang.json} 100% EN/IT parity (6 entities + 6 spawn eggs + 8 subtitles
 *       = 20 EN + 20 natural IT keys, zero collisions with {@code en_us.json}).</li>
 * </ul>
 */
class MobsV7AssetsAudioTest {

    private static final List<String> V7_CREATURES = List.of(
            "abyssal_ribbon_leviathan",
            "cavern_obsidian_beetle_titan",
            "bioluminescent_cave_axolotl",
            "crimson_tendril_weaver",
            "velvet_manta_glider",
            "prismatic_crystal_wraith"
    );

    private static final List<String> V7_SOUND_EVENTS = List.of(
            "v7_ribbon_call",
            "v7_beetle_rumble",
            "v7_axolotl_chirp",
            "v7_weaver_snare",
            "v7_manta_glide",
            "v7_wraith_chime",
            "v7_beacon_hum",
            "v7_cauldron_brew"
    );

    private static Path assetsRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void allSixV7SpawnEggsHaveGloballyUniqueTintsValidMc264DefsAndThreeLayerModels() throws IOException {
        assertEquals(6, V7_CREATURES.size());

        Set<String> seenTintPairs = new HashSet<>();
        Set<String> v7Files = V7_CREATURES.stream()
                .map(id -> id + "_spawn_egg.json")
                .collect(Collectors.toSet());

        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).toList()) {
                if (v7Files.contains(p.getFileName().toString())) {
                    continue;
                }
                JsonObject existing = parseJsonNoBom(p);
                JsonObject modelObj = existing.getAsJsonObject("model");
                if (modelObj != null && modelObj.has("tints")) {
                    JsonArray tints = modelObj.getAsJsonArray("tints");
                    if (tints.size() == 2) {
                        seenTintPairs.add(
                                tints.get(0).getAsJsonObject().get("value").getAsInt()
                                        + ":"
                                        + tints.get(1).getAsJsonObject().get("value").getAsInt()
                        );
                    }
                }
            }
        }
        assertTrue(seenTintPairs.size() >= 30,
                "Expected >=30 existing tinted spawn eggs before V7, found " + seenTintPairs.size());

        for (String mobId : V7_CREATURES) {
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
            assertTrue(seenTintPairs.add(primary + ":" + secondary),
                    eggId + ": duplicate tint pair colliding with existing spawn egg");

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
    void allEightStudioOggVorbisSfxAndSoundsFragmentAreValidMono44kHzAndOpenAlSafe() throws IOException {
        Path fragPath = fragmentsDir.resolve("_v65_mobs_v7_sounds.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing sounds fragment: " + fragPath);
        JsonObject fragment = parseJsonNoBom(fragPath);
        JsonObject sharedSounds = parseJsonNoBom(assetsRoot.resolve("sounds.json"));

        assertEquals(8, fragment.size());
        assertEquals(Set.copyOf(V7_SOUND_EVENTS), fragment.keySet());

        Path v7SoundDir = assetsRoot.resolve("sounds/mob/v7");
        assertTrue(Files.isDirectory(v7SoundDir), "Missing sounds/mob/v7 directory");
        List<Path> oggs;
        try (Stream<Path> s = Files.list(v7SoundDir)) {
            oggs = s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).sorted().toList();
        }
        assertEquals(8, oggs.size(), "Expected exact 8 OGG files under sounds/mob/v7/");

        for (String eventId : V7_SOUND_EVENTS) {
            assertTrue(sharedSounds.has(eventId), "Expected folded V7 sound event in shared sounds.json: " + eventId);

            JsonObject ev = fragment.getAsJsonObject(eventId);
            assertEquals("subtitles.latexcraft." + eventId, ev.get("subtitle").getAsString());

            JsonArray sounds = ev.getAsJsonArray("sounds");
            assertEquals(1, sounds.size());
            JsonObject sObj = sounds.get(0).getAsJsonObject();
            String name = sObj.get("name").getAsString();
            assertEquals("latexcraft:mob/v7/" + eventId, name);

            double vol = sObj.get("volume").getAsDouble();
            int atten = sObj.get("attenuation_distance").getAsInt();
            assertTrue(vol > 0.0 && vol <= 1.0,
                    eventId + ": OpenAL-unsafe volume (must be in (0, 1.0]): " + vol);
            assertTrue(atten >= 12 && atten <= 36,
                    eventId + ": attenuation_distance out of [12..36]: " + atten);

            Path oggPath = assetsRoot.resolve("sounds/" + name.substring("latexcraft:".length()) + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG file: " + oggPath);

            OggVorbisInfo info = inspectOggVorbis(oggPath);
            assertEquals(1, info.channels(), oggPath.getFileName() + ": expected mono (1 channel)");
            assertEquals(44100, info.sampleRate(), oggPath.getFileName() + ": expected 44100 Hz");
            double durSec = info.durationSeconds();
            assertTrue(durSec >= 0.7 && durSec <= 2.5,
                    oggPath.getFileName() + ": unexpected duration " + durSec + "s (expected [0.7, 2.5]s)");
        }
    }

    @Test
    void v7LangFragmentHas100PercentEnItParityNaturalItalianAndZeroSharedLangCollisions() throws IOException {
        Path fragPath = fragmentsDir.resolve("_v65_mobs_v7_lang.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing lang fragment: " + fragPath);
        JsonObject root = parseJsonNoBom(fragPath);
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (String mobId : V7_CREATURES) {
            expectedKeys.add("entity.latexcraft." + mobId);
            expectedKeys.add("item.latexcraft." + mobId + "_spawn_egg");
        }
        for (String soundId : V7_SOUND_EVENTS) {
            expectedKeys.add("subtitles.latexcraft." + soundId);
        }
        assertEquals(20, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        for (String key : expectedKeys) {
            assertTrue(existingEn.has(key), "Expected folded V7 lang key in shared en_us.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
        }
    }

    private record OggVorbisInfo(int channels, int sampleRate, long totalSamples) {
        double durationSeconds() {
            return totalSamples / (double) sampleRate;
        }
    }

    private static OggVorbisInfo inspectOggVorbis(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        assertTrue(bytes.length > 1024, oggPath.getFileName() + ": OGG file unexpectedly small");
        assertEquals('O', (char) bytes[0]);
        assertEquals('g', (char) bytes[1]);
        assertEquals('g', (char) bytes[2]);
        assertEquals('S', (char) bytes[3]);

        byte[] needle = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        int vorbisIdx = indexOf(bytes, needle);
        assertTrue(vorbisIdx >= 0 && vorbisIdx + 16 < bytes.length,
                oggPath.getFileName() + ": missing \\x01vorbis identification header");
        int channels = bytes[vorbisIdx + 11] & 0xFF;
        int sampleRate = ByteBuffer.wrap(bytes, vorbisIdx + 12, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();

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
        assertTrue(bytes.length >= 24);
        assertEquals((byte) 0x89, bytes[0]);
        assertEquals((byte) 0x50, bytes[1]);
        assertEquals((byte) 0x4E, bytes[2]);
        assertEquals((byte) 0x47, bytes[3]);
        ByteBuffer buf = ByteBuffer.wrap(bytes, 16, 8).order(ByteOrder.BIG_ENDIAN);
        return new int[]{buf.getInt(), buf.getInt()};
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
