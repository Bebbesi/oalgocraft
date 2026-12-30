package com.latexcraft.v2.mob.v4;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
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
 * Standalone Track K (v1.0.62) verification suite for the 6 Living Ambient Wildlife species:
 * <ul>
 *   <li>6 MC 26.4 spawn egg item defs, distinct ARGB tints (disjoint from all 15 V3 eggs), and models</li>
 *   <li>6 Studio Mono 44.1 kHz OGG Vorbis SFX under {@code sounds/mob/v4/*.ogg} + {@code _v62_wild_sounds.json}</li>
 *   <li>{@code _v62_wild_lang.json} 100% EN/IT parity (6 entities + 6 spawn eggs + 6 subtitles = 18 keys)</li>
 *   <li>{@code _v62_wild_spawns.json} 10-biome peaceful low-cost MC 26.4 wildlife spawn ecology</li>
 * </ul>
 */
class WildlifeV4AssetsAudioTest {

    private static final List<String> WILDLIFE_SPECIES = List.of(
            "velvet_glow_moth",
            "chrome_hummingbird",
            "rubber_slime_pup",
            "amethyst_crystal_beetle",
            "luminous_koi_swimmer",
            "cavern_crystal_wisp"
    );

    private static final List<String> EXPECTED_SOUND_EVENTS = List.of(
            "v4_moth_flutter",
            "v4_hummingbird_chirp",
            "v4_pup_squeak",
            "v4_beetle_chitter",
            "v4_koi_splash",
            "v4_wisp_chime"
    );

    private static final Set<String> PEACEFUL_CATEGORIES = Set.of(
            "ambient",
            "creature",
            "water_ambient"
    );

    private static final Set<String> AQUATIC_BIOMES = Set.of(
            "latexcraft:latex_basin",
            "latexcraft:pearlescent_latex_marsh",
            "latexcraft:bioluminescent_abyss_canyon"
    );

    private static Path assetsRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void allSixWildlifeSpawnEggsHaveValidMc264ItemDefsDistinctTintsModelsAndResolvedTextures() throws IOException {
        assertEquals(6, WILDLIFE_SPECIES.size());

        // Collect all existing V3 spawn egg tint pairs to guarantee zero collisions across all 21 tinted eggs
        Set<String> seenTintPairs = new HashSet<>();
        Set<String> v4EggFiles = WILDLIFE_SPECIES.stream().map(id -> id + "_spawn_egg.json").collect(Collectors.toSet());
        try (Stream<Path> s = Files.list(assetsRoot.resolve("items"))) {
            for (Path p : s.filter(p -> p.getFileName().toString().endsWith("_spawn_egg.json")).toList()) {
                if (v4EggFiles.contains(p.getFileName().toString())) {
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
        assertTrue(seenTintPairs.size() >= 15, "Expected >=15 existing V3 tinted spawn eggs");

        for (String mobId : WILDLIFE_SPECIES) {
            String eggId = mobId + "_spawn_egg";
            Path itemDefPath = assetsRoot.resolve("items/" + eggId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + eggId + ".json");

            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing item model: " + modelPath);

            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj);
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, modelObj.get("model").getAsString());

            JsonArray tints = modelObj.getAsJsonArray("tints");
            assertNotNull(tints);
            assertEquals(2, tints.size(), eggId + ": expected primary + secondary constant tints");
            int primary = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int secondary = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertEquals("minecraft:constant", tints.get(0).getAsJsonObject().get("type").getAsString());
            assertEquals("minecraft:constant", tints.get(1).getAsJsonObject().get("type").getAsString());
            assertNotEquals(primary, secondary, eggId + ": primary & secondary tints must differ");
            assertTrue(seenTintPairs.add(primary + ":" + secondary),
                    eggId + ": duplicate spawn egg tint pair colliding with existing V3/V4 egg");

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
    void allSixWildlifeOggVorbisFilesAndSoundsFragmentHaveValidMono44kHzHeadersAndDuration() throws IOException {
        Path fragPath = fragmentsDir.resolve("_v62_wild_sounds.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing sounds fragment: " + fragPath);
        JsonObject fragment = parseJsonNoBom(fragPath);

        assertEquals(6, fragment.size());
        assertEquals(Set.copyOf(EXPECTED_SOUND_EVENTS), fragment.keySet());

        Path v4SoundDir = assetsRoot.resolve("sounds/mob/v4");
        assertTrue(Files.isDirectory(v4SoundDir), "Missing sounds/mob/v4 directory");
        List<Path> oggFiles;
        try (Stream<Path> s = Files.list(v4SoundDir)) {
            oggFiles = s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).sorted().toList();
        }
        assertEquals(6, oggFiles.size(), "Expected exact 6 OGG files in sounds/mob/v4/");

        Set<Path> referencedOggs = new HashSet<>();
        for (String eventId : EXPECTED_SOUND_EVENTS) {
            JsonObject ev = fragment.getAsJsonObject(eventId);
            assertEquals("subtitles.latexcraft." + eventId, ev.get("subtitle").getAsString());

            JsonArray sounds = ev.getAsJsonArray("sounds");
            assertEquals(1, sounds.size());
            JsonObject sObj = sounds.get(0).getAsJsonObject();
            String name = sObj.get("name").getAsString();
            assertEquals("latexcraft:mob/v4/" + eventId, name);

            double vol = sObj.get("volume").getAsDouble();
            int atten = sObj.get("attenuation_distance").getAsInt();
            assertTrue(vol >= 0.4 && vol <= 0.9, eventId + ": volume out of gentle wildlife range: " + vol);
            assertTrue(atten >= 10 && atten <= 20, eventId + ": attenuation_distance out of [10..20]: " + atten);

            Path oggPath = assetsRoot.resolve("sounds/" + name.substring("latexcraft:".length()) + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG file: " + oggPath);
            referencedOggs.add(oggPath.normalize());

            OggVorbisInfo info = inspectOggVorbis(oggPath);
            assertEquals(1, info.channels(), oggPath.getFileName() + ": expected mono (1 channel)");
            assertEquals(44100, info.sampleRate(), oggPath.getFileName() + ": expected 44100 Hz");
            double durSec = info.durationSeconds();
            assertTrue(durSec >= 0.6 && durSec <= 3.0,
                    oggPath.getFileName() + ": unexpected duration " + durSec + "s (expected [0.6, 3.0]s)");
        }
        assertEquals(6, referencedOggs.size());
    }

    @Test
    void wildLangFragmentHas100PercentEnItParityNaturalItalianAndZeroCollisions() throws IOException {
        Path langFragPath = fragmentsDir.resolve("_v62_wild_lang.json");
        assertTrue(Files.isRegularFile(langFragPath), "Missing lang fragment: " + langFragPath);
        JsonObject root = parseJsonNoBom(langFragPath);
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (String mobId : WILDLIFE_SPECIES) {
            expectedKeys.add("entity.latexcraft." + mobId);
            expectedKeys.add("item.latexcraft." + mobId + "_spawn_egg");
        }
        for (String soundId : EXPECTED_SOUND_EVENTS) {
            expectedKeys.add("subtitles.latexcraft." + soundId);
        }
        assertEquals(18, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject existingIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (String key : expectedKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
            assertTrue(existingEn.has(key) && enVal.equals(existingEn.get(key).getAsString()),
                    "Expected wildlife lang key wired into en_us.json: " + key);
            assertTrue(existingIt.has(key) && itVal.equals(existingIt.get(key).getAsString()),
                    "Expected wildlife lang key wired into it_it.json: " + key);
        }
    }

    @Test
    void wildSpawnsFragmentCoversAllTenBiomesAndSixSpeciesWithPeacefulLowCostMc264Ecology() throws IOException {
        Path spawnsPath = fragmentsDir.resolve("_v62_wild_spawns.json");
        assertTrue(Files.isRegularFile(spawnsPath), "Missing spawns fragment: " + spawnsPath);
        String raw = readUtf8NoBom(spawnsPath);
        assertFalse(raw.contains("\"minCount\"") || raw.contains("\"maxCount\""),
                "Legacy minCount/maxCount forbidden in MC 26.4 spawns");

        JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("latexcraft:latex_dimension", root.get("dimension").getAsString());

        assertEquals(12, ModIdsV2.BIOME_IDS.size());
        Set<String> expectedBiomes = ModIdsV2.BIOME_IDS.stream()
                .filter(b -> !b.equals("bioluminescent_geode_caverns") && !b.equals("obsidian_magma_abyss"))
                .map(b -> "latexcraft:" + b)
                .collect(Collectors.toSet());
        assertEquals(10, expectedBiomes.size());

        Set<String> wildlifeFullIds = WILDLIFE_SPECIES.stream()
                .map(id -> "latexcraft:" + id)
                .collect(Collectors.toSet());

        JsonObject predicates = root.getAsJsonObject("spawn_placement_predicates");
        assertEquals(wildlifeFullIds, predicates.keySet());
        JsonObject wispPred = predicates.getAsJsonObject("latexcraft:cavern_crystal_wisp");
        assertTrue(wispPred.get("underground_only").getAsBoolean());
        assertEquals(14, wispPred.get("min_y").getAsInt());
        assertEquals(52, wispPred.get("max_y").getAsInt());

        JsonObject biomesObj = root.getAsJsonObject("biomes");
        assertEquals(expectedBiomes, biomesObj.keySet(), "Must cover all 10 Latex Dimension biomes 1:1");

        Set<String> observedSpecies = new HashSet<>();
        for (String biomeId : expectedBiomes) {
            JsonObject bObj = biomesObj.getAsJsonObject(biomeId);
            JsonObject cats = bObj.getAsJsonObject("spawns_by_category");
            JsonObject costs = bObj.getAsJsonObject("spawn_costs");
            assertNotNull(cats);
            assertNotNull(costs);
            assertFalse(cats.isEmpty(), biomeId + ": empty spawns_by_category");

            Set<String> biomeSpecies = new HashSet<>();
            for (String cat : cats.keySet()) {
                assertTrue(PEACEFUL_CATEGORIES.contains(cat),
                        biomeId + ": wildlife must use peaceful categories only, found '" + cat + "'");
                JsonArray arr = cats.getAsJsonArray(cat);
                assertFalse(arr.isEmpty(), biomeId + "/" + cat + ": empty spawner array");
                for (JsonElement el : arr) {
                    JsonObject sp = el.getAsJsonObject();
                    String mobType = sp.get("type").getAsString();
                    assertTrue(wildlifeFullIds.contains(mobType), biomeId + ": unexpected mob type " + mobType);
                    assertTrue(biomeSpecies.add(mobType), biomeId + ": duplicate spawn entry " + mobType);
                    int weight = sp.get("weight").getAsInt();
                    assertTrue(weight >= 4 && weight <= 30, biomeId + "/" + mobType + ": weight out of [4..30]: " + weight);
                    validateMc264Count(biomeId, mobType, sp.get("count"));

                    if ("latexcraft:luminous_koi_swimmer".equals(mobType)) {
                        assertEquals("water_ambient", cat);
                        assertTrue(AQUATIC_BIOMES.contains(biomeId), "Koi placed in non-aquatic biome " + biomeId);
                    }
                    if ("latexcraft:cavern_crystal_wisp".equals(mobType)) {
                        assertEquals(14, sp.get("min_y").getAsInt());
                        assertEquals(52, sp.get("max_y").getAsInt());
                    }
                    observedSpecies.add(mobType);
                }
            }

            // Every biome must include cavern_crystal_wisp underground & define low-cost spawn_costs for every wildlife species in that biome
            assertTrue(biomeSpecies.contains("latexcraft:cavern_crystal_wisp"),
                    biomeId + ": missing underground cavern_crystal_wisp");
            if (AQUATIC_BIOMES.contains(biomeId)) {
                assertTrue(biomeSpecies.contains("latexcraft:luminous_koi_swimmer"),
                        biomeId + ": aquatic biome missing luminous_koi_swimmer");
            }
            assertEquals(biomeSpecies, costs.keySet(),
                    biomeId + ": every wildlife species must define low-cost spawn_costs");
            for (String mobType : costs.keySet()) {
                JsonObject c = costs.getAsJsonObject(mobType);
                double budget = c.get("energy_budget").getAsDouble();
                double charge = c.get("charge").getAsDouble();
                assertTrue(budget > 0.0 && budget <= 0.70, biomeId + "/" + mobType + ": budget too high: " + budget);
                assertTrue(charge > 0.0 && charge <= 0.50, biomeId + "/" + mobType + ": charge too high: " + charge);
            }
        }
        assertEquals(wildlifeFullIds, observedSpecies, "All 6 Track-K wildlife species must appear across the 10 biomes");
    }

    private static void validateMc264Count(String biomeId, String mobType, JsonElement countEl) {
        assertNotNull(countEl, biomeId + "/" + mobType + ": missing count");
        if (countEl.isJsonPrimitive()) {
            int c = countEl.getAsInt();
            assertTrue(c >= 1 && c <= 3);
        } else {
            JsonObject obj = countEl.getAsJsonObject();
            assertEquals("minecraft:uniform", obj.get("type").getAsString());
            int minInc = obj.get("min_inclusive").getAsInt();
            int maxInc = obj.get("max_inclusive").getAsInt();
            assertTrue(minInc >= 1 && minInc <= maxInc && maxInc <= 3);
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
        assertTrue(vorbisIdx >= 0 && vorbisIdx + 16 < bytes.length, oggPath.getFileName() + ": missing \\x01vorbis header");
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
        assertEquals(bytes.length, offset, oggPath.getFileName() + ": trailing garbage after last Ogg page");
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
