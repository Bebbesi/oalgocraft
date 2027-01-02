package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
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
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java integrity verification suite for the complete LatexCraft soundscape
 * ({@code sounds.json}, {@link ModSoundsV2}, and every {@code .ogg} Vorbis asset on disk).
 */
class SoundscapeIntegrityTest {

    private static final byte[] VORBIS_IDENT_MAGIC = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};
    private static final Set<Integer> ALLOWED_STUDIO_SAMPLE_RATES = Set.of(44_100, 48_000);

    private static final List<String> V1_SOUND_IDS = List.of(
            ModIds.WHIP_CRACK,
            ModIds.HEEL_CLICK,
            ModIds.GOO_SQUELCH,
            ModIds.RUBBER_BOUNCE,
            ModIds.GAS_MASK_BREATH,
            ModIds.LATEX_SQUEAK,
            ModIds.BATON_SHOCK,
            ModIds.LEASH_ATTACH
    );

    private static final Map<String, Integer> PHASE5_EXPECTED_VARIANTS = Map.of(
            ModSoundsV2.VALVE_WHEEL_TURN_ID, 2,
            ModSoundsV2.MONITOR_TERMINAL_HUM_ID, 1,
            ModSoundsV2.SPECIMEN_JAR_PULSE_ID, 2,
            ModSoundsV2.GOO_VENT_HISS_ID, 2,
            ModSoundsV2.CAVE_DEEP_RESONANCE_ID, 2,
            ModSoundsV2.CRYSTAL_CLUSTER_CHIME_ID, 3
    );

    private static Path assetsRoot;

    @BeforeAll
    static void locateAssetsRoot() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
    }

    @Test
    void everySoundsJsonEntryResolvesToValidNonEmptyOggVorbisFileWithZeroOrphans() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        assertTrue(soundsJson.size() >= 65,
                "Expected >=65 sound events (8 v1 + 51 v2/v1.0.56 + 6 Phase 5), found " + soundsJson.size());

        Set<String> referencedOggs = new HashSet<>();
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String eventId = entry.getKey();
            assertTrue(entry.getValue().isJsonObject(), "sounds.json entry must be an object: " + eventId);
            JsonObject obj = entry.getValue().getAsJsonObject();

            assertTrue(obj.has("subtitle") && obj.get("subtitle").isJsonPrimitive(),
                    "Missing subtitle in sounds.json for " + eventId);
            assertEquals("subtitles.latexcraft." + eventId, obj.get("subtitle").getAsString(),
                    "Unexpected subtitle key for " + eventId);

            assertTrue(obj.has("sounds") && obj.get("sounds").isJsonArray(),
                    "Missing sounds array for " + eventId);
            JsonArray sounds = obj.getAsJsonArray("sounds");
            assertFalse(sounds.isEmpty(), "Empty sounds array for " + eventId);

            for (JsonElement sEl : sounds) {
                String ref;
                double volume = 1.0;
                double pitch = 1.0;
                int attenuation = 16;
                if (sEl.isJsonObject()) {
                    JsonObject sObj = sEl.getAsJsonObject();
                    ref = sObj.get("name").getAsString();
                    if (sObj.has("volume")) {
                        volume = sObj.get("volume").getAsDouble();
                    }
                    if (sObj.has("pitch")) {
                        pitch = sObj.get("pitch").getAsDouble();
                    }
                    if (sObj.has("attenuation_distance")) {
                        attenuation = sObj.get("attenuation_distance").getAsInt();
                    }
                } else {
                    ref = sEl.getAsString();
                }

                assertTrue(ref.startsWith("latexcraft:"), "Unexpected sound namespace for " + eventId + ": " + ref);
                String relPath = ref.substring("latexcraft:".length());
                referencedOggs.add(relPath);

                Path oggPath = assetsRoot.resolve("sounds/" + relPath + ".ogg");
                assertTrue(Files.isRegularFile(oggPath),
                        "Missing .ogg file referenced by '" + eventId + "': " + oggPath);

                OggVorbisHeader header = verifyOggVorbisFile(oggPath);
                assertTrue(ALLOWED_STUDIO_SAMPLE_RATES.contains(header.sampleRate()),
                        "Expected 44.1kHz or 48kHz Vorbis sample rate in " + relPath + ", got " + header.sampleRate());
                assertEquals(1, header.channels(),
                        "Minecraft 3D spatial audio requires mono (1ch) Vorbis in " + relPath);
                assertTrue(header.durationSeconds() >= 0.08,
                        "Expected non-zero duration (>=0.08s) in " + relPath + ", got " + header.durationSeconds());

                assertTrue(volume > 0.0 && volume <= 1.0, "Out-of-bounds volume for " + eventId + ": " + volume);
                assertTrue(pitch >= 0.5 && pitch <= 2.0, "Out-of-bounds pitch for " + eventId + ": " + pitch);
                assertTrue(attenuation >= 4 && attenuation <= 64,
                        "Out-of-bounds attenuation_distance for " + eventId + ": " + attenuation);
            }
        }

        // Verify zero unreferenced/orphan .ogg files on disk (100% bidirectional parity)
        Path soundsDir = assetsRoot.resolve("sounds");
        Set<String> diskOggs = new HashSet<>();
        try (Stream<Path> walk = Files.walk(soundsDir)) {
            walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).forEach(p -> {
                String rel = soundsDir.relativize(p).toString().replace('\\', '/');
                diskOggs.add(rel.substring(0, rel.length() - ".ogg".length()));
            });
        }
        assertEquals(213, diskOggs.size(),
                "Expected 213 studio .ogg files on disk (152 v1..v9 + 2 Wave 1 V3 + 59 Wave 2 V3)");
        assertEquals(referencedOggs, diskOggs,
                "Every .ogg file under assets/latexcraft/sounds/ must be referenced by sounds.json (zero orphans)");
    }

    @Test
    void phase5StudioSoundscapeEventsAreRegisteredInModSoundsV2AndCalibratedInSoundsJson() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));

        Set<String> registeredV2 = new HashSet<>();
        for (DeferredHolder<?, ?> holder : ModSoundsV2.SOUNDS.getEntries()) {
            registeredV2.add(holder.getId().getPath());
        }

        // All 125 v1.0.66 + 6 v1.0.67 V9 = 131 total ModSoundsV2 registrations
        Set<String> expectedV2 = new HashSet<>(ModIdsV2.SOUND_IDS);
        expectedV2.addAll(ModSoundsV2.PHASE5_STUDIO_SOUND_IDS);
        assertEquals(131, expectedV2.size(), "Expected 131 total ModSoundsV2 events");
        assertEquals(expectedV2, registeredV2,
                "ModSoundsV2 DeferredRegister entries must match v2/v1.0.56 + Phase 5 sound IDs 1:1");

        // All sounds.json keys must match V1 (8) + ModSoundsV2 (131) + V3 (2) = 141 events 1:1
        Set<String> expectedAllEvents = new HashSet<>(V1_SOUND_IDS);
        expectedAllEvents.addAll(registeredV2);
        expectedAllEvents.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3SoundIds());
        assertEquals(expectedAllEvents, soundsJson.keySet(),
                "sounds.json events must match ModSounds + ModSoundsV2 + V3 sound registrations 1:1 (zero unreferenced events)");

        // Verify each of the 6 Phase 5 studio events individually
        assertEquals(PHASE5_EXPECTED_VARIANTS.keySet(), Set.copyOf(ModSoundsV2.PHASE5_STUDIO_SOUND_IDS));
        for (Map.Entry<String, Integer> req : PHASE5_EXPECTED_VARIANTS.entrySet()) {
            String id = req.getKey();
            int expectedVariants = req.getValue();
            assertTrue(registeredV2.contains(id), "Missing ModSoundsV2 registration for " + id);
            assertTrue(soundsJson.has(id), "Missing sounds.json entry for " + id);

            JsonArray sounds = soundsJson.getAsJsonObject(id).getAsJsonArray("sounds");
            assertEquals(expectedVariants, sounds.size(),
                    "Unexpected variant count in sounds.json for " + id);

            for (JsonElement sEl : sounds) {
                assertTrue(sEl.isJsonObject(), "Phase 5 sound entries must specify explicit volume/attenuation: " + id);
                JsonObject sObj = sEl.getAsJsonObject();
                assertTrue(sObj.has("volume") && sObj.has("attenuation_distance"),
                        "Phase 5 sound missing volume or attenuation_distance: " + id);
                String relPath = sObj.get("name").getAsString().substring("latexcraft:".length());
                OggVorbisHeader hdr = verifyOggVorbisFile(assetsRoot.resolve("sounds/" + relPath + ".ogg"));

                if (ModSoundsV2.CAVE_DEEP_RESONANCE_ID.equals(id)) {
                    assertTrue(sObj.has("stream") && sObj.get("stream").getAsBoolean(),
                            "Long-tail cave_deep_resonance must set stream=true");
                    assertTrue(hdr.durationSeconds() >= 5.0,
                            "cave_deep_resonance should be a lush >=5s ambient cavern tail, got " + hdr.durationSeconds());
                } else if (ModSoundsV2.MONITOR_TERMINAL_HUM_ID.equals(id)) {
                    double vol = sObj.get("volume").getAsDouble();
                    assertTrue(vol >= 0.45 && vol <= 0.65,
                            "monitor_terminal_hum must stay subtle [0.45..0.65], got " + vol);
                    assertTrue(hdr.durationSeconds() >= 3.5,
                            "monitor_terminal_hum loop should be >=3.5s, got " + hdr.durationSeconds());
                }
            }
        }
    }

    private record OggVorbisHeader(int channels, int sampleRate, long maxGranule, double durationSeconds) {}

    private static OggVorbisHeader verifyOggVorbisFile(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        assertTrue(bytes.length > 256, "OGG file unexpectedly small (" + bytes.length + " B): " + oggPath);
        assertEquals('O', (char) bytes[0], "Missing OggS magic[0] in " + oggPath);
        assertEquals('g', (char) bytes[1], "Missing OggS magic[1] in " + oggPath);
        assertEquals('g', (char) bytes[2], "Missing OggS magic[2] in " + oggPath);
        assertEquals('S', (char) bytes[3], "Missing OggS magic[3] in " + oggPath);

        int vIdx = indexOf(bytes, VORBIS_IDENT_MAGIC, 0);
        assertTrue(vIdx >= 0 && vIdx + 16 <= bytes.length,
                "OGG container does not carry a Vorbis identification header (\\x01vorbis): " + oggPath);

        ByteBuffer bb = ByteBuffer.wrap(bytes, vIdx + 7, 9).order(ByteOrder.LITTLE_ENDIAN);
        int vorbisVersion = bb.getInt();
        int channels = Byte.toUnsignedInt(bb.get());
        int sampleRate = bb.getInt();
        assertEquals(0, vorbisVersion, "Unexpected Vorbis version in " + oggPath);
        assertTrue(channels >= 1 && channels <= 2, "Unexpected channel count in " + oggPath + ": " + channels);
        assertTrue(sampleRate >= 8_000 && sampleRate <= 96_000, "Unexpected sample rate in " + oggPath + ": " + sampleRate);

        long maxGranule = 0L;
        for (int i = 0; i <= bytes.length - 14; i++) {
            if (bytes[i] == 'O' && bytes[i + 1] == 'g' && bytes[i + 2] == 'g' && bytes[i + 3] == 'S') {
                long granule = ByteBuffer.wrap(bytes, i + 6, 8).order(ByteOrder.LITTLE_ENDIAN).getLong();
                if (granule != -1L && granule > maxGranule) {
                    maxGranule = granule;
                }
            }
        }
        assertTrue(maxGranule > 0L, "OGG Vorbis stream has zero/invalid granule position in " + oggPath);
        return new OggVorbisHeader(channels, sampleRate, maxGranule, (double) maxGranule / (double) sampleRate);
    }

    private static int indexOf(byte[] haystack, byte[] needle, int from) {
        outer:
        for (int i = from; i <= haystack.length - needle.length; i++) {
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
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + path);
        return JsonParser.parseString(raw).getAsJsonObject();
    }
}
