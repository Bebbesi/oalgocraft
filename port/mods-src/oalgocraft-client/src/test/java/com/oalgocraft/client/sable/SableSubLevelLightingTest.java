package com.oalgocraft.client.sable;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class SableSubLevelLightingTest {
    private static int pack(int block, int sky) {
        return (block << 4) | (sky << 20);
    }

    private static int blockOf(int packed) {
        return (packed >>> 4) & 0xF;
    }

    private static int skyOf(int packed) {
        return (packed >>> 20) & 0xF;
    }

    @Test
    void indoorsTorchLightIlluminatesUnlitPlotVertex() {
        int plotPacked = pack(0, 0);
        int merged = SableSubLevelLighting.mergeBlockLight(plotPacked, 12);
        assertEquals(12, blockOf(merged));
        assertEquals(0, skyOf(merged));
    }

    @Test
    void preservesBrighterPlotLightSource() {
        int plotPacked = pack(14, 0);
        int merged = SableSubLevelLighting.mergeBlockLight(plotPacked, 6);
        assertEquals(14, blockOf(merged));
        assertEquals(0, skyOf(merged));
    }

    @Test
    void preservesSkyLightAndClampsOutOfRangeValues() {
        int plotPacked = pack(2, 13);
        int mergedHigh = SableSubLevelLighting.mergeBlockLight(plotPacked, 99);
        assertEquals(15, blockOf(mergedHigh));
        assertEquals(13, skyOf(mergedHigh));

        int mergedNeg = SableSubLevelLighting.mergeBlockLight(plotPacked, -5);
        assertEquals(2, blockOf(mergedNeg));
        assertEquals(13, skyOf(mergedNeg));
    }
}
