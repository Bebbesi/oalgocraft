package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.dim.client.LatexDimensionAtmosphereV3Fx;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ParticleStatus;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.61 Track H (@deep-9):
 * <ul>
 *   <li>Zero-GC {@link LatexDimensionAtmosphereV3Fx} particle budget ({@code <= 16/tick}),
 *       4-boss aura classification, biome/dimension key parity, and source-level zero hot-path
 *       allocations.</li>
 *   <li>All 8 studio mono 44.1 kHz OGG Vorbis SFX under {@code assets/latexcraft/sounds/v3/*.ogg}
 *       with strict {@code OggS}/{@code \x01vorbis} header &amp; duration checks.</li>
 *   <li>{@code _v61_sounds.json} and EN/IT {@code _v61_ambient_vfx_audio_lang.json} fragment
 *       integrity and 100% parity.</li>
 * </ul>
 */
class LatexDimensionAtmosphereV3AndAudioTest {

    private static final byte[] VORBIS_IDENT_MAGIC = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};

    private static final List<String> EXPECTED_8_SFX = List.of(
            "v3_whip_lash",
            "v3_crystal_shatter",
            "v3_arc_lance_beam",
            "v3_seraph_dash",
            "v3_pedestal_place",
            "v3_throne_chime",
            "v3_holo_hum",
            "v3_coral_chime"
    );

    private static Path moduleRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Failed to locate latexcraft module root");
        moduleRoot = cursor;
    }

    @Test
    void atmosphereV3FxEnforcesStrictSixteenParticlesPerTickBudgetAndBossClassification() {
        assertEquals(16, LatexDimensionAtmosphereV3Fx.MAX_PARTICLES_PER_TICK);
        assertEquals(16, LatexDimensionAtmosphereV3Fx.budgetForStatus(ParticleStatus.ALL));
        assertEquals(8, LatexDimensionAtmosphereV3Fx.budgetForStatus(ParticleStatus.DECREASED));
        assertEquals(3, LatexDimensionAtmosphereV3Fx.budgetForStatus(ParticleStatus.MINIMAL));

        // Verify worst-case simultaneous sum across all 4 FX layers never exceeds 16 particles/tick
        for (ParticleStatus status : ParticleStatus.values()) {
            int maxBudget = LatexDimensionAtmosphereV3Fx.budgetForStatus(status);
            for (long tick = 0; tick < 16; tick++) {
                int sum = LatexDimensionAtmosphereV3Fx.bossMoteBudget(4, status, tick)
                        + LatexDimensionAtmosphereV3Fx.aquaticPlanktonBudget(status, tick)
                        + LatexDimensionAtmosphereV3Fx.savannaPollenBudget(status, tick)
                        + LatexDimensionAtmosphereV3Fx.nightRainRippleBudget(1.0f, status, tick);
                assertTrue(sum <= LatexDimensionAtmosphereV3Fx.MAX_PARTICLES_PER_TICK,
                        "Combined 4-layer particle budget exceeded 16/tick: " + sum);
                assertTrue(maxBudget <= LatexDimensionAtmosphereV3Fx.MAX_PARTICLES_PER_TICK);
            }
        }

        // Verify daytime / NaN night rain emits zero ripple sparks
        assertEquals(0, LatexDimensionAtmosphereV3Fx.nightRainRippleBudget(0.0f, ParticleStatus.ALL, 0L));
        assertEquals(0, LatexDimensionAtmosphereV3Fx.nightRainRippleBudget(Float.NaN, ParticleStatus.ALL, 0L));
        assertTrue(LatexDimensionAtmosphereV3Fx.nightRainRippleBudget(0.85f, ParticleStatus.ALL, 0L) > 0);

        // Verify all 4 Mega-Dungeon Boss IDs map to distinct aura palettes
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_SOVEREIGN,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(LatexDimensionAtmosphereV3Fx.BOSS_SOVEREIGN_ID));
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_BROODMOTHER,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(LatexDimensionAtmosphereV3Fx.BOSS_BROODMOTHER_ID));
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_WARDEN,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(LatexDimensionAtmosphereV3Fx.BOSS_WARDEN_ID));
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_HYDRA,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(LatexDimensionAtmosphereV3Fx.BOSS_HYDRA_ID));
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_NONE,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(Identifier.fromNamespaceAndPath("minecraft", "zombie")));
        assertEquals(LatexDimensionAtmosphereV3Fx.BOSS_KIND_NONE,
                LatexDimensionAtmosphereV3Fx.classifyBossEntityId(null));

        // Verify target biome & dimension keys match canonical IDs
        assertEquals("latexcraft:latex_dimension", LatexDimensionAtmosphereV3Fx.LATEX_DIMENSION_KEY.identifier().toString());
        assertEquals("latexcraft:latex_basin", LatexDimensionAtmosphereV3Fx.LATEX_BASIN_KEY.identifier().toString());
        assertEquals("latexcraft:pearlescent_latex_marsh", LatexDimensionAtmosphereV3Fx.PEARLESCENT_MARSH_KEY.identifier().toString());
        assertEquals("latexcraft:amethyst_crystal_savanna", LatexDimensionAtmosphereV3Fx.AMETHYST_SAVANNA_KEY.identifier().toString());

        LatexDimensionAtmosphereV3Fx.reset();
    }

    @Test
    void atmosphereV3FxSourceFollowsZeroGcHotPathAndClientSubpackageContract() throws IOException {
        Path srcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/dim/client/LatexDimensionAtmosphereV3Fx.java");
        String src = Files.readString(srcPath, StandardCharsets.UTF_8);

        assertTrue(src.contains("package com.latexcraft.v2.dim.client;"));
        assertTrue(src.contains("BlockPos.MutableBlockPos SCRATCH_POS"));
        assertFalse(src.contains("new BlockPos("), "Hot path must never allocate immutable new BlockPos(...)");
        assertFalse(src.contains("new AABB("), "Hot path must never allocate per-tick AABB");
        assertFalse(src.contains("Stream.of("), "Hot path must never allocate Stream instances");
        assertFalse(src.contains("new ArrayList"), "Hot path must never allocate per-tick ArrayList");
    }

    @Test
    void allEightStudioV3OggVorbisFilesAndSoundFragmentsAreValidAndMono44100Hz() throws IOException {
        Path soundsV3Dir = moduleRoot.resolve("src/main/resources/assets/latexcraft/sounds/v3");
        Path soundsFragPath = moduleRoot.resolve("src/test/resources/_fragments/_v61_sounds.json");
        Path langFragPath = moduleRoot.resolve("src/test/resources/_fragments/_v61_ambient_vfx_audio_lang.json");

        JsonObject soundsFrag = parseNoBom(soundsFragPath);
        JsonObject langFrag = parseNoBom(langFragPath);
        JsonObject enUs = langFrag.getAsJsonObject("en_us");
        JsonObject itIt = langFrag.getAsJsonObject("it_it");
        assertNotNull(enUs);
        assertNotNull(itIt);
        assertEquals(enUs.keySet(), itIt.keySet(), "EN/IT subtitle keys must match 1:1");
        assertEquals(Set.copyOf(EXPECTED_8_SFX), soundsFrag.keySet(),
                "_v61_sounds.json must declare all 8 exact v3_* SFX keys");

        for (String sfxId : EXPECTED_8_SFX) {
            Path oggPath = soundsV3Dir.resolve(sfxId + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing studio OGG file: " + oggPath);

            byte[] bytes = Files.readAllBytes(oggPath);
            assertTrue(bytes.length > 2048, "OGG file unexpectedly small (" + bytes.length + " B): " + sfxId);
            assertEquals('O', (char) bytes[0]);
            assertEquals('g', (char) bytes[1]);
            assertEquals('g', (char) bytes[2]);
            assertEquals('S', (char) bytes[3]);

            int vIdx = indexOf(bytes, VORBIS_IDENT_MAGIC);
            assertTrue(vIdx >= 0 && vIdx + 16 <= bytes.length, "Missing Vorbis ident header in " + sfxId);

            ByteBuffer bb = ByteBuffer.wrap(bytes, vIdx + 7, 9).order(ByteOrder.LITTLE_ENDIAN);
            int vorbisVersion = bb.getInt();
            int channels = Byte.toUnsignedInt(bb.get());
            int sampleRate = bb.getInt();
            assertEquals(0, vorbisVersion);
            assertEquals(1, channels, "Minecraft 3D spatial audio requires mono (1ch): " + sfxId);
            assertEquals(44_100, sampleRate, "Expected studio 44.1 kHz sample rate: " + sfxId);

            long maxGranule = 0L;
            for (int i = 0; i <= bytes.length - 14; i++) {
                if (bytes[i] == 'O' && bytes[i + 1] == 'g' && bytes[i + 2] == 'g' && bytes[i + 3] == 'S') {
                    long g = ByteBuffer.wrap(bytes, i + 6, 8).order(ByteOrder.LITTLE_ENDIAN).getLong();
                    if (g != -1L && g > maxGranule) {
                        maxGranule = g;
                    }
                }
            }
            double durationSec = (double) maxGranule / (double) sampleRate;
            assertTrue(durationSec >= 0.40 && durationSec <= 4.0,
                    "Unexpected duration (" + durationSec + "s) for " + sfxId);

            // Validate fragment entry & EN/IT subtitle parity
            JsonObject entry = soundsFrag.getAsJsonObject(sfxId);
            String expectedSubtitle = "subtitles.latexcraft." + sfxId;
            assertEquals(expectedSubtitle, entry.get("subtitle").getAsString());
            assertTrue(enUs.has(expectedSubtitle) && !enUs.get(expectedSubtitle).getAsString().isBlank());
            assertTrue(itIt.has(expectedSubtitle) && !itIt.get(expectedSubtitle).getAsString().isBlank());

            JsonArray sounds = entry.getAsJsonArray("sounds");
            assertEquals(1, sounds.size());
            JsonElement sEl = sounds.get(0);
            JsonObject sObj = sEl.getAsJsonObject();
            assertEquals("latexcraft:v3/" + sfxId, sObj.get("name").getAsString());
            double vol = sObj.get("volume").getAsDouble();
            int atten = sObj.get("attenuation_distance").getAsInt();
            assertTrue(vol > 0.0 && vol <= 1.0);
            assertTrue(atten >= 8 && atten <= 32);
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
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
