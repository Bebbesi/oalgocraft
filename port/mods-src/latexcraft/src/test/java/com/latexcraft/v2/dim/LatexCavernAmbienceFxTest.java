package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.dim.client.LatexCavernAmbienceFx;
import com.latexcraft.v2.dimension.ModDimensionV2;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.server.level.ParticleStatus;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for {@link LatexCavernAmbienceFx}: depth/skylight gating math,
 * per-tick spore throttling across {@link ParticleStatus}, bioluminescent RGB palette &amp; audio
 * bounds, interned dimension key parity, and bytecode-level zero server-class / OpenGL coupling.
 */
class LatexCavernAmbienceFxTest {

    @Test
    void undergroundDepthAndSkylightGatingRespectsExactThresholds() {
        assertEquals(56.0, LatexCavernAmbienceFx.MAX_CAVERN_Y, 1e-9);
        assertEquals(4, LatexCavernAmbienceFx.MAX_CAVERN_SKY_LIGHT);

        // Exact boundary checks for Y < 56.0 and 0 <= skyLight <= 4
        assertTrue(LatexCavernAmbienceFx.isInUndergroundCavern(55.99, 0));
        assertTrue(LatexCavernAmbienceFx.isInUndergroundCavern(55.99, 4));
        assertTrue(LatexCavernAmbienceFx.isInUndergroundCavern(-32.0, 0));
        assertTrue(LatexCavernAmbienceFx.isInUndergroundCavern(0.0, 2));

        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(56.0, 0));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(64.0, 0));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(40.0, 5));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(10.0, 15));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(20.0, -1));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(Double.NaN, 0));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(Double.POSITIVE_INFINITY, 0));
        assertFalse(LatexCavernAmbienceFx.isInUndergroundCavern(Double.NEGATIVE_INFINITY, 0));
    }

    @Test
    void cavernIntensityScalesSmoothlyAndMonotonicallyWithDepthAndDarkness() {
        // Outside cavern -> strict 0.0f
        assertEquals(0.0f, LatexCavernAmbienceFx.computeCavernIntensity(56.0, 0), 1e-6f);
        assertEquals(0.0f, LatexCavernAmbienceFx.computeCavernIntensity(70.0, 0), 1e-6f);
        assertEquals(0.0f, LatexCavernAmbienceFx.computeCavernIntensity(20.0, 5), 1e-6f);
        assertEquals(0.0f, LatexCavernAmbienceFx.computeCavernIntensity(Double.NaN, 0), 1e-6f);

        // Deepest pitch-dark cavern reaches exact 1.0f
        assertEquals(1.0f, LatexCavernAmbienceFx.computeCavernIntensity(LatexCavernAmbienceFx.DEEP_CAVERN_Y, 0), 1e-6f);
        assertEquals(1.0f, LatexCavernAmbienceFx.computeCavernIntensity(-48.0, 0), 1e-6f);

        // Monotonically non-decreasing as Y descends from 55.5 down to -10.0
        float prevDepth = LatexCavernAmbienceFx.computeCavernIntensity(55.5, 0);
        assertTrue(prevDepth > 0.30f && prevDepth < 0.45f, "Shallow cavern floor=" + prevDepth);
        for (double y = 54.0; y >= -10.0; y -= 1.0) {
            float cur = LatexCavernAmbienceFx.computeCavernIntensity(y, 0);
            assertTrue(Float.isFinite(cur) && cur >= 0.0f && cur <= 1.0f, "Invalid intensity at y=" + y);
            assertTrue(cur >= prevDepth - 1e-6f, "Depth intensity must not drop as Y descends: y=" + y);
            assertTrue(cur - prevDepth < 0.06f, "Abrupt jump in depth intensity at y=" + y);
            prevDepth = cur;
        }

        // Strictly decreasing as sky light brightens from 0 -> 4 -> 5
        float prevSky = LatexCavernAmbienceFx.computeCavernIntensity(20.0, 0);
        for (int sky = 1; sky <= 5; sky++) {
            float cur = LatexCavernAmbienceFx.computeCavernIntensity(20.0, sky);
            assertTrue(cur < prevSky, "Intensity must decrease as sky light increases: sky=" + sky);
            prevSky = cur;
        }
        assertEquals(0.0f, prevSky, 1e-6f);
    }

    @Test
    void sporeThrottlingAndCeilingIntervalsRespectParticleStatusAndBounds() {
        // Zero/invalid intensity never spawns spores
        assertEquals(0, LatexCavernAmbienceFx.computeSporeCountForTick(0.0f, ParticleStatus.ALL, 0L));
        assertEquals(0, LatexCavernAmbienceFx.computeSporeCountForTick(-0.5f, ParticleStatus.ALL, 0L));
        assertEquals(0, LatexCavernAmbienceFx.computeSporeCountForTick(Float.NaN, ParticleStatus.ALL, 0L));

        // ParticleStatus.ALL spawns 2..4 spores per active tick (throttled on odd ticks at shallow < 0.30)
        assertEquals(4, LatexCavernAmbienceFx.computeSporeCountForTick(1.0f, ParticleStatus.ALL, 1L));
        assertEquals(3, LatexCavernAmbienceFx.computeSporeCountForTick(0.50f, ParticleStatus.ALL, 1L));
        assertEquals(2, LatexCavernAmbienceFx.computeSporeCountForTick(0.20f, ParticleStatus.ALL, 2L));
        assertEquals(0, LatexCavernAmbienceFx.computeSporeCountForTick(0.20f, ParticleStatus.ALL, 3L));

        for (float intensity = 0.05f; intensity <= 1.0f; intensity += 0.05f) {
            for (long tick = 0; tick < 8; tick++) {
                int allCount = LatexCavernAmbienceFx.computeSporeCountForTick(intensity, ParticleStatus.ALL, tick);
                assertTrue(allCount == 0 || (allCount >= 2 && allCount <= 4),
                        "ALL spore count must be 0 or in [2,4], got " + allCount);

                int decCount = LatexCavernAmbienceFx.computeSporeCountForTick(intensity, ParticleStatus.DECREASED, tick);
                assertTrue(decCount >= 0 && decCount <= 2, "DECREASED spore count out of bounds: " + decCount);
                if ((tick & 1L) != 0L) {
                    assertEquals(0, decCount, "DECREASED must throttle odd ticks");
                }

                int minCount = LatexCavernAmbienceFx.computeSporeCountForTick(intensity, ParticleStatus.MINIMAL, tick);
                assertTrue(minCount == 0 || minCount == 1, "MINIMAL spore count out of bounds: " + minCount);
                if ((tick & 3L) != 0L) {
                    assertEquals(0, minCount, "MINIMAL must throttle 3 of 4 ticks");
                }
            }
        }

        // Ceiling scan intervals widen cleanly for reduced particle settings
        int scanAll = LatexCavernAmbienceFx.ceilingScanIntervalFor(ParticleStatus.ALL);
        int scanDec = LatexCavernAmbienceFx.ceilingScanIntervalFor(ParticleStatus.DECREASED);
        int scanMin = LatexCavernAmbienceFx.ceilingScanIntervalFor(ParticleStatus.MINIMAL);
        assertTrue(scanAll > 0 && scanDec > scanAll && scanMin > scanDec);
    }

    @Test
    void paletteColorsAudioBoundsSoundIdsAndDimensionKeyMatchSpec() {
        // Exact bioluminescent palette hex codes
        assertEquals(0xE848A8, LatexCavernAmbienceFx.ROSE_MAGENTA_RGB);
        assertEquals(0x8838E8, LatexCavernAmbienceFx.DEEP_VIOLET_RGB);
        assertEquals(0x3CE8FF, LatexCavernAmbienceFx.CYAN_CRYSTAL_RGB);

        assertEquals(0, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.00f));
        assertEquals(0, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.43f));
        assertEquals(1, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.44f));
        assertEquals(1, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.73f));
        assertEquals(2, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.74f));
        assertEquals(2, LatexCavernAmbienceFx.chooseSporePaletteIndex(0.99f));

        // Audio volume strictly inside [0.18, 0.28] across all inputs
        assertEquals(0.18f, LatexCavernAmbienceFx.AUDIO_MIN_VOLUME, 1e-6f);
        assertEquals(0.28f, LatexCavernAmbienceFx.AUDIO_MAX_VOLUME, 1e-6f);
        for (float intensity : new float[]{-1.0f, 0.0f, 0.25f, 0.5f, 1.0f, 2.0f, Float.NaN}) {
            for (float jitter : new float[]{-0.5f, 0.0f, 0.5f, 1.0f, 1.5f, Float.NaN}) {
                float vol = LatexCavernAmbienceFx.computeAmbientAudioVolume(intensity, jitter);
                assertTrue(Float.isFinite(vol) && vol >= 0.18f - 1e-6f && vol <= 0.28f + 1e-6f,
                        "Volume out of [0.18, 0.28]: " + vol);
            }
        }
        assertEquals(0.18f, LatexCavernAmbienceFx.computeAmbientAudioVolume(0.0f, 0.0f), 1e-6f);
        assertEquals(0.28f, LatexCavernAmbienceFx.computeAmbientAudioVolume(1.0f, 1.0f), 1e-6f);

        // Audio cooldown bounds
        int dripMin = LatexCavernAmbienceFx.computeDripAudioCooldownTicks(1.0f, 0.0f);
        int dripMax = LatexCavernAmbienceFx.computeDripAudioCooldownTicks(0.0f, 1.0f);
        assertTrue(dripMin >= 80 && dripMax <= 220 && dripMax > dripMin);

        int chimeMin = LatexCavernAmbienceFx.computeChimeAudioCooldownTicks(1.0f, 0.0f);
        int chimeMax = LatexCavernAmbienceFx.computeChimeAudioCooldownTicks(0.0f, 1.0f);
        assertTrue(chimeMin >= 160 && chimeMax <= 380 && chimeMax > chimeMin);

        // Registered ModSoundsV2 IDs & interned ResourceKey parity with ModDimensionV2
        assertEquals("latexcraft:dim_ambient_drip", LatexCavernAmbienceFx.DIM_AMBIENT_DRIP_ID.toString());
        assertEquals("latexcraft:dim_crystal_chime", LatexCavernAmbienceFx.DIM_CRYSTAL_CHIME_ID.toString());
        assertTrue(ModSoundsV2.V56_NEW_SOUND_IDS.contains(ModIdsV2.DIM_AMBIENT_DRIP));
        assertTrue(ModSoundsV2.V56_NEW_SOUND_IDS.contains(ModIdsV2.DIM_CRYSTAL_CHIME));
        assertSame(ModDimensionV2.LATEX_DIMENSION_KEY, LatexCavernAmbienceFx.LATEX_DIMENSION_KEY);

        // Reset hygiene
        LatexCavernAmbienceFx.reset();
        assertEquals(0, LatexCavernAmbienceFx.activeDripCount());
    }

    @Test
    void compiledBytecodeHasZeroServerClassOrOpenGlOrIrisCoupling() throws IOException {
        byte[] classBytes = loadClassBytes(LatexCavernAmbienceFx.class);
        Set<String> referencedClasses = parseConstantPoolClassNames(classBytes);
        assertFalse(referencedClasses.isEmpty(), "Constant pool class list must not be empty");

        // Verify expected client-side & mutable-pos types are actually present
        assertTrue(referencedClasses.contains("net/minecraft/client/multiplayer/ClientLevel"));
        assertTrue(referencedClasses.contains("net/minecraft/core/BlockPos$MutableBlockPos"));
        assertTrue(referencedClasses.contains("net/minecraft/core/particles/DustParticleOptions"));

        for (String cls : referencedClasses) {
            // Strictly forbid server-side runtime classes (ParticleStatus is MC's client option enum)
            if (cls.startsWith("net/minecraft/server/")) {
                assertEquals(
                        "net/minecraft/server/level/ParticleStatus",
                        cls,
                        "Forbidden server-side class dependency in LatexCavernAmbienceFx: " + cls
                );
            }
            assertFalse(
                    cls.startsWith("com/latexcraft/v2/dimension/ModDimensionV2"),
                    "Unnecessary coupling to server-command class ModDimensionV2: " + cls
            );
            assertFalse(
                    cls.startsWith("org/lwjgl/opengl/"),
                    "Forbidden legacy OpenGL class dependency: " + cls
            );
            assertFalse(
                    cls.startsWith("net/irisshaders/") || cls.startsWith("net/coderbot/iris/"),
                    "Forbidden hard Iris class dependency: " + cls
            );
        }
    }

    private static byte[] loadClassBytes(Class<?> clazz) throws IOException {
        String resourcePath = clazz.getName().replace('.', '/') + ".class";
        try (InputStream in = clazz.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    /** Parses JVMS constant-pool {@code CONSTANT_Class} entries from raw {@code .class} bytes. */
    private static Set<String> parseConstantPoolClassNames(byte[] classBytes) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            int magic = in.readInt();
            assertEquals(0xCAFEBABE, magic, "Invalid Java classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();

            String[] utf8 = new String[cpCount];
            List<Integer> classNameIndices = new ArrayList<>();

            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF(); // CONSTANT_Utf8
                    case 3, 4 -> in.skipBytes(4);     // Integer, Float
                    case 5, 6 -> {
                        in.skipBytes(8);              // Long, Double occupy 2 slots
                        i++;
                    }
                    case 7 -> classNameIndices.add(in.readUnsignedShort()); // CONSTANT_Class
                    case 8, 16, 19, 20 -> in.skipBytes(2); // String, MethodType, Module, Package
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4); // Fieldref..InvokeDynamic
                    case 15 -> in.skipBytes(3);       // MethodHandle
                    default -> fail("Unsupported constant pool tag " + tag + " at index " + i);
                }
            }

            Set<String> classNames = new HashSet<>();
            for (int idx : classNameIndices) {
                if (idx > 0 && idx < cpCount && utf8[idx] != null) {
                    classNames.add(utf8[idx]);
                }
            }
            return classNames;
        }
    }
}
