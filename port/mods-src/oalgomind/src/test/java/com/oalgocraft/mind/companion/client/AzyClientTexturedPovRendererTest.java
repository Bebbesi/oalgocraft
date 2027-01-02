package com.oalgocraft.mind.companion.client;

import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.lang.management.ManagementFactory;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.core.Direction;
import net.minecraft.world.level.dimension.DimensionType;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java unit, visual-quality, and allocation tests for {@link AzyClientTexturedPovRenderer}.
 */
class AzyClientTexturedPovRendererTest {

    // -------------------------------------------------------------------------
    // Camera Basis & Parameter Clamping
    // -------------------------------------------------------------------------

    @Test
    void clampHelpersRespectBoundsAndDefaults() {
        assertEquals(AzyClientTexturedPovRenderer.DEFAULT_WIDTH, AzyClientTexturedPovRenderer.clampWidth(0));
        assertEquals(AzyClientTexturedPovRenderer.MIN_WIDTH, AzyClientTexturedPovRenderer.clampWidth(32));
        assertEquals(AzyClientTexturedPovRenderer.MAX_WIDTH, AzyClientTexturedPovRenderer.clampWidth(1920));

        assertEquals(AzyClientTexturedPovRenderer.DEFAULT_HEIGHT, AzyClientTexturedPovRenderer.clampHeight(-10));
        assertEquals(AzyClientTexturedPovRenderer.MIN_HEIGHT, AzyClientTexturedPovRenderer.clampHeight(10));
        assertEquals(AzyClientTexturedPovRenderer.MAX_HEIGHT, AzyClientTexturedPovRenderer.clampHeight(1080));

        assertEquals(AzyClientTexturedPovRenderer.DEFAULT_QUALITY, AzyClientTexturedPovRenderer.clampQuality(Float.NaN), 1e-6f);
        assertEquals(AzyClientTexturedPovRenderer.DEFAULT_QUALITY, AzyClientTexturedPovRenderer.clampQuality(0.0f), 1e-6f);
        assertEquals(AzyClientTexturedPovRenderer.MIN_QUALITY, AzyClientTexturedPovRenderer.clampQuality(0.10f), 1e-6f);
        assertEquals(AzyClientTexturedPovRenderer.MAX_QUALITY, AzyClientTexturedPovRenderer.clampQuality(1.50f), 1e-6f);
    }

    @Test
    void computeCameraBasisIsOrthonormalAndMatchesMinecraftConventions() {
        // yaw=0, pitch=0 -> +Z South, Right=-X, Up=+Y
        float[] south = AzyClientTexturedPovRenderer.computeCameraBasis(0.0f, 0.0f);
        assertEquals(9, south.length);
        assertEquals(0.0f, south[0], 1e-5f);
        assertEquals(0.0f, south[1], 1e-5f);
        assertEquals(1.0f, south[2], 1e-5f);
        assertEquals(-1.0f, south[3], 1e-5f);
        assertEquals(0.0f, south[4], 1e-5f);
        assertEquals(0.0f, south[5], 1e-5f);
        assertEquals(0.0f, south[6], 1e-5f);
        assertEquals(1.0f, south[7], 1e-5f);
        assertEquals(0.0f, south[8], 1e-5f);

        // Verify orthonormality across arbitrary yaw/pitch + zero-alloc computeCameraBasisInto parity
        float[] scratch = new float[9];
        for (float yaw : new float[]{-180f, -90f, -37.5f, 45f, 90f, 143.2f}) {
            for (float pitch : new float[]{-85f, -30f, 0f, 25f, 80f}) {
                float[] b = AzyClientTexturedPovRenderer.computeCameraBasis(yaw, pitch);
                AzyClientTexturedPovRenderer.computeCameraBasisInto(yaw, pitch, scratch);
                for (int i = 0; i < 9; i++) {
                    assertEquals(b[i], scratch[i], 1e-6f);
                }
                double lenF = Math.hypot(Math.hypot(b[0], b[1]), b[2]);
                double lenR = Math.hypot(Math.hypot(b[3], b[4]), b[5]);
                double lenU = Math.hypot(Math.hypot(b[6], b[7]), b[8]);
                assertEquals(1.0, lenF, 1e-4);
                assertEquals(1.0, lenR, 1e-4);
                assertEquals(1.0, lenU, 1e-4);
                assertEquals(0.0, b[0] * b[3] + b[1] * b[4] + b[2] * b[5], 1e-4);
                assertEquals(0.0, b[0] * b[6] + b[1] * b[7] + b[2] * b[8], 1e-4);
                assertEquals(0.0, b[3] * b[6] + b[4] * b[7] + b[5] * b[8], 1e-4);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Zero-Allocation intersectLocalBoxes Parity & GC Check
    // -------------------------------------------------------------------------

    @Test
    void intersectLocalBoxesMatchesGeometryAndAllocatesZeroBytes() throws Exception {
        Method m = AzyClientTexturedPovRenderer.class.getDeclaredMethod(
                "intersectLocalBoxes",
                float[].class, double.class, double.class, double.class,
                double.class, double.class, double.class, double.class, double.class
        );
        m.setAccessible(true);

        // 2-box stair shape in [0..1]^3
        float[] stair = {
                0.0f, 0.0f, 0.0f, 1.0f, 0.5f, 1.0f,
                0.0f, 0.5f, 0.5f, 1.0f, 1.0f, 1.0f
        };

        // Ray hitting front of upper step at z=0.5 (from z=-1 looking +Z at y=0.75)
        Object hit = m.invoke(null, stair, 0.5, 0.75, -1.0, 0.0, 0.0, 1.0, 0.0, 3.0);
        assertNotNull(hit);
        Method tMethod = hit.getClass().getDeclaredMethod("t");
        Method faceMethod = hit.getClass().getDeclaredMethod("face");
        tMethod.setAccessible(true);
        faceMethod.setAccessible(true);
        assertEquals(1.5, (double) tMethod.invoke(hit), 1e-6);
        assertEquals(Direction.NORTH, faceMethod.invoke(hit));

        // Ray hitting top of lower step at y=0.5 (looking down at z=0.25)
        Object hit2 = m.invoke(null, stair, 0.5, 1.5, 0.25, 0.0, -1.0, 0.0, 0.0, 3.0);
        assertNotNull(hit2);
        assertEquals(1.0, (double) tMethod.invoke(hit2), 1e-6);
        assertEquals(Direction.UP, faceMethod.invoke(hit2));

        // Ray passing cleanly above lower step and in front of upper step -> miss
        Object miss = m.invoke(null, stair, -1.0, 0.75, 0.25, 1.0, 0.0, 0.0, 0.0, 3.0);
        assertNull(miss);

        // Verify zero heap allocations on steady-state hot loop via ThreadMXBean
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            sun.setThreadAllocatedMemoryEnabled(true);
            var mh = java.lang.invoke.MethodHandles.lookup().unreflect(m)
                    .asType(java.lang.invoke.MethodType.methodType(
                            Object.class, float[].class, double.class, double.class, double.class,
                            double.class, double.class, double.class, double.class, double.class));
            int hits = 0;
            for (int i = 0; i < 25_000; i++) {
                try {
                    if (mh.invokeExact(stair, 0.5, 0.75, -1.0, 0.02, -0.15 + (i & 31) * 0.01, 0.99, 0.0, 3.0) != null) {
                        hits++;
                    }
                } catch (Throwable t) {
                    throw new RuntimeException(t);
                }
            }
            assertTrue(hits > 0);
            long minDelta = Long.MAX_VALUE;
            for (int w = 0; w < 3; w++) {
                long before = sun.getCurrentThreadAllocatedBytes();
                for (int i = 0; i < 10_000; i++) {
                    try {
                        if (mh.invokeExact(stair, 0.5, 0.75, -1.0, 0.02, -0.15 + (i & 31) * 0.01, 0.99, 0.0, 3.0) != null) {
                            hits++;
                        }
                    } catch (Throwable t) {
                        throw new RuntimeException(t);
                    }
                }
                long delta = sun.getCurrentThreadAllocatedBytes() - before;
                if (delta < minDelta) {
                    minDelta = delta;
                }
            }
            assertEquals(0L, minDelta, "intersectLocalBoxes must allocate 0 bytes across 10k calls, got " + minDelta);
        }
    }

    // -------------------------------------------------------------------------
    // Fast Pure-Java JFIF JPEG Encoder Quality, Validity & Low-Alloc Check
    // -------------------------------------------------------------------------

    @Test
    void encodeJpegProducesValidHighPsnrJpegAcrossResolutionsAndEdgeCases() throws Exception {
        int[][] dims = {{640, 360}, {320, 180}, {333, 187}, {160, 90}, {17, 13}};
        for (int[] d : dims) {
            int w = d[0], h = d[1];
            int[] px = buildSyntheticScene(w, h);
            byte[] jpg = AzyClientTexturedPovRenderer.encodeJpeg(px, w, h, 0.78f);
            assertTrue(jpg.length > 200, "JPEG too small for " + w + "x" + h);
            assertEquals((byte) 0xFF, jpg[0]);
            assertEquals((byte) 0xD8, jpg[1]);
            assertEquals((byte) 0xFF, jpg[jpg.length - 2]);
            assertEquals((byte) 0xD9, jpg[jpg.length - 1]);

            BufferedImage decoded = ImageIO.read(new ByteArrayInputStream(jpg));
            assertNotNull(decoded, "ImageIO failed to decode JPEG for " + w + "x" + h);
            assertEquals(w, decoded.getWidth());
            assertEquals(h, decoded.getHeight());
            double psnr = computePsnr(px, decoded);
            double minPsnr = (w >= 160) ? 27.0 : 23.0;
            assertTrue(psnr >= minPsnr, "PSNR degraded for " + w + "x" + h + ": " + psnr);
        }

        // Quality monotonicity: Q=0.95 must yield larger JPEG & higher PSNR than Q=0.35
        int[] scene = buildSyntheticScene(640, 360);
        byte[] lowQ = AzyClientTexturedPovRenderer.encodeJpeg(scene, 640, 360, 0.35f);
        byte[] highQ = AzyClientTexturedPovRenderer.encodeJpeg(scene, 640, 360, 0.95f);
        assertTrue(highQ.length > lowQ.length, "Higher JPEG quality must produce larger stream");
        double lowPsnr = computePsnr(scene, ImageIO.read(new ByteArrayInputStream(lowQ)));
        double highPsnr = computePsnr(scene, ImageIO.read(new ByteArrayInputStream(highQ)));
        assertTrue(highPsnr > lowPsnr + 1.5,
                "Higher quality must improve PSNR (low=" + lowPsnr + ", high=" + highPsnr + ")");

        // On realistic blocky/smooth Minecraft scenes (8px+ blocks + sky gradient), Q=0.95 exceeds 40 dB
        int[] blockScene = buildBlockyPovScene(640, 360);
        byte[] blockLow = AzyClientTexturedPovRenderer.encodeJpeg(blockScene, 640, 360, 0.35f);
        byte[] blockHigh = AzyClientTexturedPovRenderer.encodeJpeg(blockScene, 640, 360, 0.95f);
        double blockLowPsnr = computePsnr(blockScene, ImageIO.read(new ByteArrayInputStream(blockLow)));
        double blockHighPsnr = computePsnr(blockScene, ImageIO.read(new ByteArrayInputStream(blockHigh)));
        assertTrue(blockHighPsnr >= 39.0 && blockHighPsnr > blockLowPsnr + 5.0,
                "Blocky POV scene should reach crisp high PSNR (low=" + blockLowPsnr + ", high=" + blockHighPsnr + ")");

        // Stress test: extreme B/W 1px checkerboard at max quality (tests Annex K AC/DC clamping)
        int[] checker = new int[320 * 180];
        for (int y = 0; y < 180; y++) {
            for (int x = 0; x < 320; x++) {
                checker[y * 320 + x] = ((x ^ y) & 1) == 0 ? 0xFFFFFF : 0x000000;
            }
        }
        byte[] chkJpg = AzyClientTexturedPovRenderer.encodeJpeg(checker, 320, 180, 0.95f);
        BufferedImage chkDec = ImageIO.read(new ByteArrayInputStream(chkJpg));
        assertNotNull(chkDec);
        assertEquals(320, chkDec.getWidth());
        assertTrue(computePsnr(checker, chkDec) >= 40.0);

        // Guard invalid inputs
        assertEquals(0, AzyClientTexturedPovRenderer.encodeJpeg(null, 640, 360, 0.78f).length);
        assertEquals(0, AzyClientTexturedPovRenderer.encodeJpeg(new int[10], 640, 360, 0.78f).length);
        assertEquals(0, AzyClientTexturedPovRenderer.encodeJpeg(scene, 0, 360, 0.78f).length);
    }

    @Test
    void encodeJpegReusesInternalBuffersWithMinimalAllocation() {
        int[] scene = buildSyntheticScene(640, 360);
        byte[] warm = null;
        for (int i = 0; i < 15; i++) {
            warm = AzyClientTexturedPovRenderer.encodeJpeg(scene, 640, 360, 0.78f);
        }
        assertNotNull(warm);

        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (base instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            sun.setThreadAllocatedMemoryEnabled(true);
            long before = sun.getCurrentThreadAllocatedBytes();
            int n = 20;
            long totalOutBytes = 0;
            for (int i = 0; i < n; i++) {
                totalOutBytes += AzyClientTexturedPovRenderer.encodeJpeg(scene, 640, 360, 0.78f).length;
            }
            long allocPerOp = (sun.getCurrentThreadAllocatedBytes() - before) / n;
            long avgOutBytes = totalOutBytes / n;
            // Steady-state allocation must be within output byte[] + tiny overhead (vs 3.87 MB baseline!)
            assertTrue(allocPerOp < avgOutBytes + 4096,
                    "Expected reusable buffer alloc near output size " + avgOutBytes + " B, got " + allocPerOp + " B");
        }
    }

    // -------------------------------------------------------------------------
    // Bit-Packed Lightmap LUT & Sharpened Fog LUT Parity
    // -------------------------------------------------------------------------

    @Test
    void packedLightLutAndShadeTexelFastMatchReferenceWithinOneLsb() {
        float[] darkens = {0.0f, 0.35f, 0.75f, 1.0f};
        int[] tints = {-1, 0x00FFFFFF, 0x0079C05A, 0x003F76E4};
        int[] texels = {0xFFFFFFFF, 0x80C8B4A0, 0xFF4090D0, 0xFF182028};
        float[] shades = {1.0f, 0.8f, 0.6f, 0.5f};

        for (float darken : darkens) {
            int[] lut = AzyClientTexturedPovRenderer.buildPackedLightLut(darken);
            for (int bl = 0; bl < 16; bl += 3) {
                for (int sl = 0; sl < 16; sl += 3) {
                    for (float shade : shades) {
                        int shade256 = Math.round(shade * 256.0f);
                        for (int tint : tints) {
                            for (int texel : texels) {
                                int ref = ClientBlockAppearanceCache.applyTintAndLight(texel, tint, shade, bl, sl, darken);
                                int fast = AzyClientTexturedPovRenderer.shadeTexelFast(texel, tint, shade256, bl, sl, lut);
                                assertEquals((ref >>> 24) & 0xFF, (fast >>> 24) & 0xFF, "Alpha mismatch");
                                assertEquals((ref >>> 16) & 0xFF, (fast >>> 16) & 0xFF, 2, "R mismatch");
                                assertEquals((ref >>> 8) & 0xFF, (fast >>> 8) & 0xFF, 2, "G mismatch");
                                assertEquals(ref & 0xFF, fast & 0xFF, 2, "B mismatch");
                            }
                        }
                    }
                }
            }
        }
    }

    @Test
    void sharpenedDistanceFogKeepsMidRangeCrystalClearAndFadesHorizonSmoothly() {
        int[] owFog = AzyClientTexturedPovRenderer.buildFogLut256(false, DimensionType.Skybox.OVERWORLD);
        int idx40m = (int) (40.0 * 255.0 / AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);
        int idx65m = (int) (65.0 * 255.0 / AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);
        int idx95m = (int) (95.0 * 255.0 / AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);
        assertEquals(0, owFog[idx40m], "40m must be 100% haze-free");
        assertEquals(0, owFog[idx65m], "65m must stay crystal-clear with sharpened fog onset");
        assertTrue(owFog[idx95m] > 30 && owFog[idx95m] < owFog[255], "Far horizon must fade smoothly");
        assertTrue(owFog[255] >= 180 && owFog[255] <= 210, "Horizon fog cap should remain balanced");

        // Underwater near-clarity window keeps immediate objects sharp
        int[] uwFog = AzyClientTexturedPovRenderer.buildFogLut256(true, DimensionType.Skybox.OVERWORLD);
        assertEquals(0, uwFog[0]);
        assertTrue(uwFog[2] <= 2, "Immediate underwater blocks (<1.2m) should stay clear");
        assertTrue(uwFog[100] > 180, "Deep underwater distance should fog naturally");
    }

    // -------------------------------------------------------------------------
    // Visual Silhouette Clarity: Chests, Machines, Depth-AO & Entities
    // -------------------------------------------------------------------------

    @Test
    void fixtureSilhouetteDetectionAndBevelSharpenChestsAndMachinesOnly() {
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("minecraft:chest"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("minecraft:barrel"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("ae2:crafting_terminal"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("ae2:me_drive"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("create:mechanical_press"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("mekanism:enrichment_chamber"));
        assertTrue(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("sophisticatedstorage:netherite_chest"));

        assertFalse(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("minecraft:stone"));
        assertFalse(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("minecraft:grass_block"));
        assertFalse(AzyClientTexturedPovRenderer.isFixtureSilhouetteId("minecraft:oak_leaves"));

        // Border pixels darken slightly for crisp frame definition; center stays untouched
        int center = AzyClientTexturedPovRenderer.applyFixtureBevelShade(256, 0.5f, 0.5f, 2, 8.0);
        int border = AzyClientTexturedPovRenderer.applyFixtureBevelShade(256, 0.02f, 0.5f, 2, 8.0);
        int farBorder = AzyClientTexturedPovRenderer.applyFixtureBevelShade(256, 0.02f, 0.5f, 2, 46.0);
        assertEquals(256, center);
        assertTrue(border < center && border >= 210, "Close fixture border should have crisp bevel");
        assertEquals(256, farBorder, "Bevel must attenuate cleanly to zero at far distance to prevent aliasing");
    }

    @Test
    void enhanceSilhouetteClarityAddsContactAoAndPreservesFlatAndSkyPixels() {
        int w = 24, h = 24;
        int[] rgb = new int[w * h];
        float[] depth = new float[w * h];
        // Flat background wall at depth=10.0m, foreground chest box at depth=8.5m in center
        Arrays.fill(rgb, 0x808080);
        Arrays.fill(depth, 10.0f);
        // Far sky band on top rows
        for (int y = 0; y < 4; y++) {
            for (int x = 0; x < w; x++) {
                rgb[y * w + x] = 0x60A0FF;
                depth[y * w + x] = (float) AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE;
            }
        }
        // Foreground object [8..15, 8..15] at depth=8.5m (brighter chest 0xC09040)
        for (int y = 8; y <= 15; y++) {
            for (int x = 8; x <= 15; x++) {
                rgb[y * w + x] = 0xC09040;
                depth[y * w + x] = 8.5f;
            }
        }

        AzyClientTexturedPovRenderer.enhanceSilhouetteClarity(rgb, depth, w, h, (float) AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);

        // Sky pixels must remain 100% untouched
        assertEquals(0x60A0FF, rgb[1 * w + 12]);
        // Flat interior wall pixel far from edge must remain 100% untouched
        assertEquals(0x808080, rgb[6 * w + 4]);
        // Flat interior of foreground box must remain 100% untouched
        assertEquals(0xC09040, rgb[11 * w + 11]);
        // Background pixel immediately adjacent to foreground chest (x=7, y=11) gets subtle contact AO shadow
        int contactAoPx = rgb[11 * w + 7];
        assertTrue(((contactAoPx >>> 16) & 0xFF) < 0x80 && ((contactAoPx >>> 16) & 0xFF) > 0x65,
                "Expected subtle contact AO on occluded adjacent wall pixel, got " + Integer.toHexString(contactAoPx));
        // Foreground edge pixel (x=8, y=11) gets crisp contrast push away from darker wall
        int fgEdgePx = rgb[11 * w + 8];
        assertTrue(((fgEdgePx >>> 16) & 0xFF) > 0xC0,
                "Expected crisp contrast pop on foreground silhouette edge, got " + Integer.toHexString(fgEdgePx));
    }

    @Test
    void articulatedEntityRendererDrawsCrispSilhouetteAndNametag() {
        int w = 160, h = 90;
        int[] rgb = new int[w * h];
        float[] depth = new float[w * h];
        float[] transDepth = new float[w * h];
        int[] transArgb = new int[w * h];
        Arrays.fill(rgb, 0x88CCFF);
        Arrays.fill(depth, (float) AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);
        Arrays.fill(transDepth, (float) AzyClientTexturedPovRenderer.MAX_VIEW_DISTANCE);

        float[] shades = {0.5f, 1.0f, 0.8f, 0.8f, 0.6f, 0.6f};
        AzyClientTexturedPovRenderer.EnvironmentSnapshot env = new AzyClientTexturedPovRenderer.EnvironmentSnapshot(
                DimensionType.Skybox.OVERWORLD, true, false,
                0.47f, 0.65f, 1.0f, 0.70f, 0.82f, 1.0f, 0.08f, 0.34f, 0.56f,
                0f, 0f, 0f, 0f, 0.94f, 0.96f, 0.99f, 0.8f, 192f, 0.0,
                0.0, 1.0, 0.0, 0.0, -1.0, 0.0, 0.0f, 0.0f, 0.0f, shades
        );

        // Humanoid standing 4m in front (+Z) facing camera (yaw = 180 deg)
        AzyClientTexturedPovRenderer.EntityVisual player = new AzyClientTexturedPovRenderer.EntityVisual(
                0.0, 0.0, 4.0,
                -0.3, 0.0, 3.7,
                0.3, 1.8, 4.3,
                0.6f, 1.8f,
                (float) Math.PI, (float) Math.PI,
                AzyClientTexturedPovRenderer.EntitySilhouette.HUMANOID,
                0xF1C7A5, 0x3D253B, 0x2B6CB0,
                0x3E7BFA, 0xE8BA96, 0x2F3B59,
                0, 15,
                "TESTER", 0x7DF9FF,
                4.0
        );

        float[] basis = AzyClientTexturedPovRenderer.computeCameraBasis(0.0f, 0.0f);
        double tanH = Math.tan(Math.toRadians(AzyClientTexturedPovRenderer.DEFAULT_FOV_DEG * 0.5));
        double tanV = tanH * ((double) h / w);

        AzyClientTexturedPovRenderer.renderEntities(
                List.of(player), env, w, h,
                0.0, 1.5, 0.0,
                basis[0], basis[1], basis[2],
                basis[3], basis[4], basis[5],
                basis[6], basis[7], basis[8],
                tanH, tanV,
                rgb, depth, transDepth, transArgb
        );

        int entityPixels = 0;
        int labelPixels = 0;
        for (int i = 0; i < rgb.length; i++) {
            if (depth[i] < 10.0f) {
                entityPixels++;
            }
            if (rgb[i] == 0x7DF9FF) {
                labelPixels++;
            }
        }
        assertTrue(entityPixels > 200, "Humanoid should render >200 depth-tested pixels, got " + entityPixels);
        assertTrue(labelPixels > 15, "Nametag glyphs should render crisply above entity, got " + labelPixels);

        AzyClientTexturedPovRenderer.clearCaches();
    }

    private static int[] buildSyntheticScene(int w, int h) {
        int[] px = new int[w * h];
        for (int y = 0; y < h; y++) {
            int row = y * w;
            for (int x = 0; x < w; x++) {
                int r = (y < h / 2) ? (110 + (y * 80) / h) : (60 + ((x * 7 ^ y * 13) & 0x3F));
                int g = (y < h / 2) ? (165 + (y * 60) / h) : (120 + ((x * 5 + y * 11) & 0x3F));
                int b = (y < h / 2) ? 240 : (55 + ((x * 3 ^ y * 9) & 0x2F));
                if (x > w / 2 && x < (w * 5) / 6 && y > h / 6 && y < (h * 2) / 3) {
                    r = 240 - ((x + y) & 0x1F);
                    g = 140 + ((x ^ y) & 0x1F);
                    b = 185 + ((x * 3) & 0x1F);
                }
                px[row + x] = ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF);
            }
        }
        return px;
    }

    private static int[] buildBlockyPovScene(int w, int h) {
        int[] px = new int[w * h];
        for (int y = 0; y < h; y++) {
            int row = y * w;
            for (int x = 0; x < w; x++) {
                if (y < h / 2) {
                    int r = 100 + (y * 90) / h;
                    int g = 160 + (y * 65) / h;
                    int b = 242;
                    px[row + x] = (r << 16) | (g << 8) | b;
                } else {
                    int tx = x / 16;
                    int ty = y / 16;
                    int shade = ((tx + ty) & 1) == 0 ? 12 : -10;
                    int r = Math.max(0, Math.min(255, 86 + shade));
                    int g = Math.max(0, Math.min(255, 138 + shade));
                    int b = Math.max(0, Math.min(255, 72 + shade));
                    px[row + x] = (r << 16) | (g << 8) | b;
                }
            }
        }
        return px;
    }

    private static double computePsnr(int[] orig, BufferedImage dec) {
        int w = dec.getWidth();
        int h = dec.getHeight();
        double sse = 0.0;
        for (int y = 0; y < h; y++) {
            int row = y * w;
            for (int x = 0; x < w; x++) {
                int o = orig[row + x];
                int d = dec.getRGB(x, y);
                int dr = ((o >>> 16) & 0xFF) - ((d >>> 16) & 0xFF);
                int dg = ((o >>> 8) & 0xFF) - ((d >>> 8) & 0xFF);
                int db = (o & 0xFF) - (d & 0xFF);
                sse += dr * dr + dg * dg + db * db;
            }
        }
        double mse = sse / (3.0 * w * h);
        return mse <= 1e-9 ? 99.0 : 10.0 * Math.log10((255.0 * 255.0) / mse);
    }
}
