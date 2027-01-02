package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Unit tests for Engine C ({@link AzyServerPovSynthesizer}):
 * verifies camera ray directions, headless JPEG encoding ({@code FF D8 ... FF D9}),
 * sky/dimension/weather gradients, modded biome block shading &amp; procedural micro-textures,
 * 3D Amanatides-Woo DDA translucency &amp; entity depth-testing, JSON schema contract,
 * zero client imports, and 320x180 render performance.
 */
class AzyServerPovSynthesizerTest {

    @Test
    void computeRayDirMatchesMinecraftYawPitchAndViewportOrientation() {
        int w = 321;
        int h = 181;
        int cx = w / 2;
        int cy = h / 2;

        // Yaw 0, Pitch 0 -> +Z (South)
        double[] south = AzyServerPovSynthesizer.computeRayDir(0f, 0f, 78f, cx, cy, w, h);
        assertUnitVector(south);
        assertEquals(0.0, south[0], 1e-6);
        assertEquals(0.0, south[1], 1e-6);
        assertEquals(1.0, south[2], 1e-6);

        // Yaw 90 -> -X (West)
        double[] west = AzyServerPovSynthesizer.computeRayDir(90f, 0f, 78f, cx, cy, w, h);
        assertUnitVector(west);
        assertEquals(-1.0, west[0], 1e-6);
        assertEquals(0.0, west[1], 1e-6);
        assertEquals(0.0, west[2], 1e-6);

        // Yaw -90 -> +X (East)
        double[] east = AzyServerPovSynthesizer.computeRayDir(-90f, 0f, 78f, cx, cy, w, h);
        assertUnitVector(east);
        assertEquals(1.0, east[0], 1e-6);
        assertEquals(0.0, east[1], 1e-6);
        assertEquals(0.0, east[2], 1e-6);

        // Yaw 180 -> -Z (North)
        double[] north = AzyServerPovSynthesizer.computeRayDir(180f, 0f, 78f, cx, cy, w, h);
        assertUnitVector(north);
        assertEquals(0.0, north[0], 1e-6);
        assertEquals(0.0, north[1], 1e-6);
        assertEquals(-1.0, north[2], 1e-6);

        // Pitch -45 -> looking UP (+Y); Pitch +45 -> looking DOWN (-Y)
        double[] lookUp = AzyServerPovSynthesizer.computeRayDir(0f, -45f, 78f, cx, cy, w, h);
        double[] lookDown = AzyServerPovSynthesizer.computeRayDir(0f, 45f, 78f, cx, cy, w, h);
        assertUnitVector(lookUp);
        assertUnitVector(lookDown);
        assertEquals(Math.sqrt(0.5), lookUp[1], 1e-6);
        assertEquals(-Math.sqrt(0.5), lookDown[1], 1e-6);

        // Facing South (+Z): screen left is East (+X), screen right is West (-X), top is +Y, bottom is -Y.
        double[] leftEdge = AzyServerPovSynthesizer.computeRayDir(0f, 0f, 78f, 0, cy, w, h);
        double[] rightEdge = AzyServerPovSynthesizer.computeRayDir(0f, 0f, 78f, w - 1, cy, w, h);
        double[] topEdge = AzyServerPovSynthesizer.computeRayDir(0f, 0f, 78f, cx, 0, w, h);
        double[] bottomEdge = AzyServerPovSynthesizer.computeRayDir(0f, 0f, 78f, cx, h - 1, w, h);
        assertUnitVector(leftEdge);
        assertUnitVector(rightEdge);
        assertUnitVector(topEdge);
        assertUnitVector(bottomEdge);
        assertTrue(leftEdge[0] > 0.5, "Left pixel when facing South should lean East (+X), got " + leftEdge[0]);
        assertTrue(rightEdge[0] < -0.5, "Right pixel when facing South should lean West (-X), got " + rightEdge[0]);
        assertTrue(topEdge[1] > 0.5, "Top pixel should lean Up (+Y), got " + topEdge[1]);
        assertTrue(bottomEdge[1] < -0.5, "Bottom pixel should lean Down (-Y), got " + bottomEdge[1]);

        // Extreme pitch stays singularity-free and unit-length.
        double[] straightDown = AzyServerPovSynthesizer.computeRayDir(37f, 90f, 78f, 0, 0, w, h);
        assertUnitVector(straightDown);
    }

    @Test
    void encodeJpegProducesValidHeaderFooterDimensionsAndQualityScaling() throws IOException {
        int w = 320;
        int h = 180;
        int[] pixels = new int[w * h];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int r = (x * 255) / w;
                int g = (y * 255) / h;
                int b = ((x ^ y) * 3) & 0xFF;
                pixels[y * w + x] = (r << 16) | (g << 8) | b;
            }
        }

        byte[] highQ = AzyServerPovSynthesizer.encodeJpeg(pixels, w, h, 0.92f);
        byte[] lowQ = AzyServerPovSynthesizer.encodeJpeg(pixels, w, h, 0.30f);

        assertValidJpeg(highQ, w, h);
        assertValidJpeg(lowQ, w, h);
        assertTrue(highQ.length > lowQ.length,
                "Higher JPEG quality should produce more bytes (" + highQ.length + " vs " + lowQ.length + ")");

        // Clamping & quality normalization checks.
        assertEquals(320, AzyServerPovSynthesizer.clampWidth(0));
        assertEquals(160, AzyServerPovSynthesizer.clampWidth(64));
        assertEquals(640, AzyServerPovSynthesizer.clampWidth(1920));
        assertEquals(180, AzyServerPovSynthesizer.clampHeight(-1));
        assertEquals(90, AzyServerPovSynthesizer.clampHeight(20));
        assertEquals(360, AzyServerPovSynthesizer.clampHeight(1080));
        assertEquals(0.78f, AzyServerPovSynthesizer.normalizeQuality(0f), 1e-4f);
        assertEquals(0.78f, AzyServerPovSynthesizer.normalizeQuality(78f), 1e-4f);
    }

    @Test
    void skyGradientRespondsToTimeWeatherAndDimensions() {
        int noonZenith = AzyServerPovSynthesizer.computeSkyRgb(0, 0.9, 0.4, 6000L, 0f, 0f, "minecraft:overworld");
        int midnightZenith = AzyServerPovSynthesizer.computeSkyRgb(0, 0.9, 0.4, 18000L, 0f, 0f, "minecraft:overworld");
        int sunsetHorizon = AzyServerPovSynthesizer.computeSkyRgb(0, 0.02, 1.0, 12000L, 0f, 0f, "minecraft:overworld");
        int noonHorizon = AzyServerPovSynthesizer.computeSkyRgb(0, 0.02, 1.0, 6000L, 0f, 0f, "minecraft:overworld");
        int thunderNoon = AzyServerPovSynthesizer.computeSkyRgb(0, 0.9, 0.4, 6000L, 1.0f, 1.0f, "minecraft:overworld");

        // Noon is bright blue; midnight is dark.
        assertTrue(blue(noonZenith) > red(noonZenith), "Noon sky must be blue-dominant");
        assertTrue(luminance(noonZenith) > luminance(midnightZenith) + 80.0,
                "Noon must be much brighter than midnight");
        // Sunset horizon is warm orange (red > blue) vs cool blue-white noon horizon.
        assertTrue(red(sunsetHorizon) > blue(sunsetHorizon),
                "Sunset horizon should be warm red/orange");
        assertTrue(blue(noonHorizon) >= red(noonHorizon),
                "Noon horizon should be cool blue/azure");
        // Thunderstorms noticeably darken the sky.
        assertTrue(luminance(thunderNoon) < luminance(noonZenith) - 40.0,
                "Thunderstorm should darken daytime sky");

        // Dimension skies
        int nether = AzyServerPovSynthesizer.computeSkyRgb(0, 0.05, 1.0, 6000L, 0f, 0f, "minecraft:the_nether");
        int theEnd = AzyServerPovSynthesizer.computeSkyRgb(0, 0.3, 0.95, 6000L, 0f, 0f, "minecraft:the_end");
        int latexDim = AzyServerPovSynthesizer.computeSkyRgb(0, 0.05, 1.0, 6000L, 0f, 0f, "latexcraft:latex_dimension");

        assertTrue(red(nether) > green(nether) * 2 && red(nether) > blue(nether) * 2,
                "Nether sky should be crimson/red");
        assertTrue(luminance(theEnd) < 40.0 && blue(theEnd) >= green(theEnd),
                "The End sky should be dark violet void");
        assertTrue(red(latexDim) > green(latexDim) && blue(latexDim) > green(latexDim),
                "Latex dimension sky should be purple/violet");
    }

    @Test
    void shadeBlockRgbHandlesBiomeHintsDirectionalLightingEmissivesAndMicroTexture() {
        // Modded & vanilla colorful foliage hints
        int cherry = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:cherry_leaves", 0x007C00, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int sakura = AzyServerPovSynthesizer.shadeBlockRgb("biomesoplenty:sakura_leaves", 0x007C00, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int jacaranda = AzyServerPovSynthesizer.shadeBlockRgb("biomesoplenty:jacaranda_leaves", 0x007C00, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int latex = AzyServerPovSynthesizer.shadeBlockRgb("latexcraft:latex_tree_leaves", 0x007C00, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int autumn = AzyServerPovSynthesizer.shadeBlockRgb("autumnity:orange_maple_leaves", 0x007C00, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int water = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:water", 0x4040FF, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);

        assertTrue(red(cherry) > green(cherry) + 30 && blue(cherry) > green(cherry),
                "Cherry leaves must shade pink even if server MapColor was green");
        assertTrue(red(sakura) > green(sakura) + 30, "Sakura leaves must shade pink");
        assertTrue(blue(jacaranda) > green(jacaranda) + 25 && red(jacaranda) > green(jacaranda),
                "Jacaranda leaves must shade purple/lavender");
        assertTrue(blue(latex) > green(latex) + 25 && red(latex) > green(latex),
                "LatexCraft leaves must shade purple");
        assertTrue(red(autumn) > green(autumn) + 25 && green(autumn) > blue(autumn) + 20,
                "Autumn maple leaves must shade warm orange");
        assertTrue(blue(water) > red(water) + 60, "Water must shade vivid blue");

        // Directional face shading hierarchy: UP > NORTH/SOUTH > EAST/WEST > DOWN
        int stoneUp = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:stone", 0x707070, AzyServerPovSynthesizer.FACE_UP, 0.5, 0.5);
        int stoneNorth = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:stone", 0x707070, AzyServerPovSynthesizer.FACE_NORTH, 0.5, 0.5);
        int stoneEast = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:stone", 0x707070, AzyServerPovSynthesizer.FACE_EAST, 0.5, 0.5);
        int stoneDown = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:stone", 0x707070, AzyServerPovSynthesizer.FACE_DOWN, 0.5, 0.5);
        assertTrue(luminance(stoneUp) > luminance(stoneNorth), "Top face must be brighter than North face");
        assertTrue(luminance(stoneNorth) > luminance(stoneEast), "North face must be brighter than East face");
        assertTrue(luminance(stoneEast) > luminance(stoneDown), "East face must be brighter than Bottom face");

        // Emissives stay bright in pitch-black caves while non-emissive stone dims dramatically.
        int darkStone = AzyServerPovSynthesizer.shadeBlockRgb(
                "minecraft:stone", 0x808080, AzyServerPovSynthesizer.FACE_NORTH, 0.5, 0.5,
                1, 20, 1, 0, 0, 0, 0.0f);
        int darkGlowstone = AzyServerPovSynthesizer.shadeBlockRgb(
                "minecraft:glowstone", 0xF5D25A, AzyServerPovSynthesizer.FACE_NORTH, 0.5, 0.5,
                1, 20, 1, 0, 0, 15, 0.0f);
        assertTrue(luminance(darkGlowstone) > luminance(darkStone) + 120.0,
                "Emissive glowstone must stay bright in zero light");

        // Procedural micro-texture check: bricks have mortar seams; leaves are dappled (not flat!).
        int brickMortar = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:bricks", 0x993333, AzyServerPovSynthesizer.FACE_NORTH, 0.3, 0.01);
        int brickBody = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:bricks", 0x993333, AzyServerPovSynthesizer.FACE_NORTH, 0.3, 0.15);
        assertTrue(luminance(brickBody) > luminance(brickMortar) + 12.0,
                "Bricks must have visible darker mortar lines");

        Set<Integer> leafSwatches = new HashSet<>();
        for (int iy = 0; iy < 8; iy++) {
            for (int ix = 0; ix < 8; ix++) {
                leafSwatches.add(AzyServerPovSynthesizer.shadeBlockRgb(
                        "minecraft:cherry_leaves", 0xF299BC, AzyServerPovSynthesizer.FACE_NORTH,
                        (ix + 0.5) / 8.0, (iy + 0.5) / 8.0));
            }
        }
        assertTrue(leafSwatches.size() >= 4,
                "Leaves must have multi-tone procedural dappled micro-texture, got " + leafSwatches.size());

        // Grass block side: top edge is green overhang, bottom half is brown dirt.
        int grassSideTop = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:grass_block", 0x5CA83C, AzyServerPovSynthesizer.FACE_NORTH, 0.5, 0.95);
        int grassSideLow = AzyServerPovSynthesizer.shadeBlockRgb("minecraft:grass_block", 0x5CA83C, AzyServerPovSynthesizer.FACE_NORTH, 0.5, 0.25);
        assertTrue(green(grassSideTop) > red(grassSideTop), "Grass side top edge should be green");
        assertTrue(red(grassSideLow) > green(grassSideLow), "Grass side lower half should be warm brown dirt");
    }

    @Test
    void fullDdaSceneRendersGlassWindowCherryTreeEntitiesAndJsonContract() throws IOException {
        SyntheticWorld world = buildRealisticTestWorld();

        // Kaira standing outside behind the glass window at z=7, slightly left (x=1.5), clearly visible.
        AzyServerPovSynthesizer.EntityBox kaira = new AzyServerPovSynthesizer.EntityBox(
                1.2, 64.0, 6.7, 1.8, 65.8, 7.3,
                AzyServerPovSynthesizer.EntityVisualKind.PLAYER, "Kaira", "minecraft:player");
        // Hostile zombie completely occluded behind an opaque brick wall at x=-4, z=9 (wall at z=5).
        AzyServerPovSynthesizer.EntityBox hiddenZombie = new AzyServerPovSynthesizer.EntityBox(
                -4.3, 64.0, 8.7, -3.7, 65.8, 9.3,
                AzyServerPovSynthesizer.EntityVisualKind.HOSTILE, "Zombie", "minecraft:zombie");

        AzyServerPovSynthesizer.SynthesizedPovFrame frame = AzyServerPovSynthesizer.renderScene(
                world,
                List.of(kaira, hiddenZombie),
                0.5, 65.62, 0.5,
                0.0f, 0.0f, // Facing South (+Z) directly through glass window toward cherry tree
                78.0f, 48.0,
                320, 180, 0.78f,
                6000L, 0.0f, 0.0f, "minecraft:overworld");

        assertEquals(320, frame.width());
        assertEquals(180, frame.height());
        assertValidJpeg(frame.jpegBytes(), 320, 180);

        // Verify exact JSON schema with and without base64.
        JsonObject withB64 = frame.toJson(true);
        assertTrue(withB64.get("ok").getAsBoolean());
        assertEquals("server_pov_synthesizer", withB64.get("mode").getAsString());
        assertEquals("server_dda_rgb", withB64.get("engine").getAsString());
        assertEquals("jpeg", withB64.get("format").getAsString());
        assertEquals("image/jpeg", withB64.get("contentType").getAsString());
        assertEquals(320, withB64.get("width").getAsInt());
        assertEquals(180, withB64.get("height").getAsInt());
        assertEquals(frame.jpegBytes().length, withB64.get("bytes").getAsInt());
        assertTrue(withB64.get("captureMs").getAsLong() >= 0L);
        assertEquals(0.0, withB64.get("yaw").getAsDouble(), 1e-3);
        assertEquals(0.0, withB64.get("pitch").getAsDouble(), 1e-3);

        JsonObject ch = withB64.getAsJsonObject("crosshair");
        assertNotNull(ch);
        assertEquals("minecraft:glass", ch.get("blockId").getAsString());
        assertTrue(ch.get("distance").getAsDouble() > 3.0 && ch.get("distance").getAsDouble() < 4.0);
        // Through the glass window, center ray sees the pink cherry tree!
        assertEquals("minecraft:cherry_leaves", ch.get("behindGlassBlockId").getAsString());
        assertEquals("rosa/ciliegio", ch.get("behindGlassColorIt").getAsString());

        String b64 = withB64.get("base64").getAsString();
        assertFalse(b64.isEmpty());
        byte[] decodedBytes = Base64.getDecoder().decode(b64);
        assertEquals(frame.jpegBytes().length, decodedBytes.length);

        JsonObject withoutB64 = frame.toJson(false);
        assertNull(withoutB64.get("base64"));

        // Verify decoded image pixels actually show pink cherry leaves THROUGH the glass window!
        BufferedImage img = ImageIO.read(new ByteArrayInputStream(frame.jpegBytes()));
        int centerRgb = img.getRGB(160, 90) & 0xFFFFFF;
        assertTrue(red(centerRgb) > green(centerRgb) + 15,
                "Center pixel looking through glass at cherry tree should preserve pink cherry hue, got 0x"
                        + Integer.toHexString(centerRgb));

        // Verify Kaira's blue player silhouette is visible through glass on the left side (x=+1.5 -> left of center when facing +Z).
        boolean sawKairaBlue = false;
        for (int py = 80; py < 130; py++) {
            for (int px = 115; px < 155; px++) {
                int rgb = img.getRGB(px, py) & 0xFFFFFF;
                if (blue(rgb) > red(rgb) + 45 && blue(rgb) > 120) {
                    sawKairaBlue = true;
                    break;
                }
            }
        }
        assertTrue(sawKairaBlue, "Kaira's blue player silhouette must be visible in front of camera");

        // Verify occluded hostile zombie behind solid brick wall at x=-4 (right of center) does NOT leak red/green through wall.
        // Wall is at z=5 from x=-6..-2, y=64..67 (stone_bricks gray-neutral).
        int wallRgb = img.getRGB(235, 95) & 0xFFFFFF;
        assertTrue(Math.abs(red(wallRgb) - blue(wallRgb)) < 35,
                "Solid stone brick wall must occlude zombie behind it, got 0x" + Integer.toHexString(wallRgb));
    }

    @Test
    void synthesizePovHandlesNullArgumentsGracefully() {
        JsonObject err = AzyServerPovSynthesizer.synthesizePov(
                null, null, 320, 180, 0.78f, 0f, 0f, false, true);
        assertFalse(err.get("ok").getAsBoolean());
        assertNotNull(err.get("error"));
    }

    @Test
    void performance320x180WarmRenderCompletesQuickly() throws IOException {
        SyntheticWorld world = buildRealisticTestWorld();
        List<AzyServerPovSynthesizer.EntityBox> entities = List.of(
                new AzyServerPovSynthesizer.EntityBox(
                        1.2, 64.0, 6.7, 1.8, 65.8, 7.3,
                        AzyServerPovSynthesizer.EntityVisualKind.PLAYER, "Kaira", "minecraft:player")
        );

        // Warm up JIT + ImageIO JPEG writer.
        for (int i = 0; i < 4; i++) {
            AzyServerPovSynthesizer.renderScene(
                    world, entities, 0.5, 65.62, 0.5,
                    12.0f, -4.0f, 78.0f, 48.0, 320, 180, 0.78f,
                    6000L, 0.0f, 0.0f, "minecraft:overworld");
        }

        int runs = 5;
        long totalNs = 0L;
        int lastBytes = 0;
        for (int i = 0; i < runs; i++) {
            long t0 = System.nanoTime();
            AzyServerPovSynthesizer.SynthesizedPovFrame f = AzyServerPovSynthesizer.renderScene(
                    world, entities, 0.5, 65.62, 0.5,
                    i * 5.0f, -3.0f, 78.0f, 48.0, 320, 180, 0.78f,
                    6000L, 0.0f, 0.0f, "minecraft:overworld");
            totalNs += (System.nanoTime() - t0);
            lastBytes = f.jpegBytes().length;
        }
        double avgMs = (totalNs / (double) runs) / 1_000_000.0;
        System.out.printf("[AzyServerPovSynthesizerTest] 320x180 warm avg=%.2f ms (jpeg=%d bytes)%n",
                avgMs, lastBytes);

        // Strict target is < 20ms on desktop/server CPUs; allow 100ms ceiling for loaded CI boxes.
        assertTrue(avgMs < 100.0, "320x180 warm synthesis + JPEG took too long: " + avgMs + " ms");
    }

    @Test
    void skyOnlyCrosshairAndUnderwaterCameraWorkCleanly() throws IOException {
        SyntheticWorld emptyWorld = new SyntheticWorld();
        AzyServerPovSynthesizer.SynthesizedPovFrame skyFrame = AzyServerPovSynthesizer.renderScene(
                emptyWorld, List.of(), 0.5, 80.0, 0.5,
                0f, -20f, 78f, 48.0, 160, 90, 0.78f,
                6000L, 0f, 0f, "minecraft:overworld");
        assertValidJpeg(skyFrame.jpegBytes(), 160, 90);
        assertEquals("minecraft:air", skyFrame.crosshair().blockId());
        assertEquals("cielo", skyFrame.crosshair().colorIt());
        assertEquals(48.0, skyFrame.crosshair().distance(), 1e-3);

        // Submerged eye inside water applies blue underwater veil without crashing.
        AzyServerPovSynthesizer.VoxelMaterial water =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:water", 0x2B74D8, 0);
        for (int x = -3; x <= 3; x++) {
            for (int y = 60; y <= 66; y++) {
                for (int z = -3; z <= 3; z++) {
                    emptyWorld.set(x, y, z, water);
                }
            }
        }
        AzyServerPovSynthesizer.SynthesizedPovFrame wetFrame = AzyServerPovSynthesizer.renderScene(
                emptyWorld, List.of(), 0.5, 63.5, 0.5,
                0f, 0f, 78f, 48.0, 160, 90, 0.78f,
                6000L, 0f, 0f, "minecraft:overworld");
        assertValidJpeg(wetFrame.jpegBytes(), 160, 90);
        BufferedImage wetImg = ImageIO.read(new ByteArrayInputStream(wetFrame.jpegBytes()));
        int center = wetImg.getRGB(80, 45) & 0xFFFFFF;
        assertTrue(blue(center) > red(center) + 30,
                "Underwater POV should be strongly blue-tinted, got 0x" + Integer.toHexString(center));
    }

    @Test
    void synthesizerSourceHasZeroClientImports() throws IOException {
        Path rel = Path.of("src", "main", "java", "com", "oalgocraft", "mind",
                "companion", "ai", "AzyServerPovSynthesizer.java");
        Path dir = Path.of("").toAbsolutePath();
        Path src = null;
        for (int i = 0; i < 6 && dir != null; i++) {
            Path candidate = dir.resolve(rel);
            if (Files.exists(candidate)) {
                src = candidate;
                break;
            }
            dir = dir.getParent();
        }
        assertNotNull(src, "Source file should exist above " + Path.of("").toAbsolutePath());
        String content = Files.readString(src);
        assertFalse(content.contains("import net.minecraft.client."),
                "AzyServerPovSynthesizer must have ZERO net.minecraft.client.* imports");
        assertFalse(content.contains("import net.neoforged.neoforge.client."),
                "AzyServerPovSynthesizer must have ZERO net.neoforged.neoforge.client.* imports");
        assertFalse(content.contains("import dev.fbxskins."),
                "AzyServerPovSynthesizer must have ZERO dev.fbxskins.* imports");
    }

    @Test
    void fastJpegEncoderMatchesHighPsnrAcrossStandardAndOddDimensions() throws IOException {
        int[][] dims = {{160, 90}, {320, 180}, {640, 360}, {161, 91}, {325, 183}};
        for (int[] dim : dims) {
            int w = dim[0];
            int h = dim[1];
            int[] pixels = new int[w * h];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int r = (x * 220) / Math.max(1, w) + 18;
                    int g = (y * 200) / Math.max(1, h) + 28;
                    int b = ((x + y) * 180) / Math.max(1, w + h) + 32;
                    // Add sharp color blocks simulating Minecraft voxel edges.
                    if (x > w / 3 && x < (w * 2) / 3 && y > h / 3 && y < (h * 2) / 3) {
                        r = 240;
                        g = 148;
                        b = 188;
                    }
                    pixels[y * w + x] = (r << 16) | (g << 8) | b;
                }
            }

            byte[] jpg78 = AzyServerPovSynthesizer.encodeJpeg(pixels, w, h, 0.78f);
            byte[] jpg92 = AzyServerPovSynthesizer.encodeJpeg(pixels, w, h, 0.92f);
            assertValidJpeg(jpg78, w, h);
            assertValidJpeg(jpg92, w, h);
            assertTrue(jpg92.length >= jpg78.length,
                    "Q=0.92 should be >= Q=0.78 for " + w + "x" + h);

            double psnr78 = computePsnr(pixels, ImageIO.read(new ByteArrayInputStream(jpg78)), w, h);
            double psnr92 = computePsnr(pixels, ImageIO.read(new ByteArrayInputStream(jpg92)), w, h);
            assertTrue(psnr78 >= 33.0, "Expected crisp PSNR >= 33 dB at Q=0.78 for " + w + "x" + h + ", got " + psnr78);
            assertTrue(psnr92 >= 38.0, "Expected high PSNR >= 38 dB at Q=0.92 for " + w + "x" + h + ", got " + psnr92);
        }

        // BufferedImage overload also works cleanly.
        BufferedImage bi = new BufferedImage(176, 99, BufferedImage.TYPE_INT_ARGB);
        for (int y = 0; y < 99; y++) {
            for (int x = 0; x < 176; x++) {
                bi.setRGB(x, y, 0xFF000000 | ((x & 0xFF) << 16) | ((y & 0xFF) << 8) | 0x80);
            }
        }
        byte[] biJpg = AzyServerPovSynthesizer.encodeJpeg(bi, 0.80f);
        assertValidJpeg(biJpg, 176, 99);
    }

    @Test
    void fastPngEncoderIsLosslessBitExact() throws IOException {
        int[][] dims = {{160, 90}, {321, 181}};
        for (int[] dim : dims) {
            int w = dim[0];
            int h = dim[1];
            int[] pixels = new int[w * h];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    pixels[y * w + x] = (((x * 13) & 0xFF) << 16) | (((y * 17) & 0xFF) << 8) | (((x ^ y) * 7) & 0xFF);
                }
            }
            byte[] png = AzyServerPovSynthesizer.encodePng(pixels, w, h);
            assertNotNull(png);
            assertTrue(png.length > 64);
            // PNG magic signature 89 50 4E 47 0D 0A 1A 0A
            assertEquals((byte) 0x89, png[0]);
            assertEquals((byte) 'P', png[1]);
            assertEquals((byte) 'N', png[2]);
            assertEquals((byte) 'G', png[3]);

            BufferedImage decoded = ImageIO.read(new ByteArrayInputStream(png));
            assertNotNull(decoded);
            assertEquals(w, decoded.getWidth());
            assertEquals(h, decoded.getHeight());
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    assertEquals(pixels[y * w + x], decoded.getRGB(x, y) & 0x00FFFFFF,
                            "PNG pixel mismatch at (" + x + "," + y + ")");
                }
            }
        }
    }

    @Test
    void emptySectionSkippingProducesBitExactPixelsComparedToStepByStepDda() throws IOException {
        SyntheticWorld fastWorld = buildRealisticTestWorld();
        // Wrap the exact same voxels with isSectionAir disabled to verify O(1) section-jump equivalence.
        AzyServerPovSynthesizer.VoxelWorld stepByStepWorld = new AzyServerPovSynthesizer.VoxelWorld() {
            @Override
            public int minY() {
                return fastWorld.minY();
            }

            @Override
            public int maxY() {
                return fastWorld.maxY();
            }

            @Override
            public boolean isSectionAir(int x, int y, int z) {
                return false;
            }

            @Override
            public AzyServerPovSynthesizer.VoxelMaterial sampleBlock(int x, int y, int z) {
                return fastWorld.sampleBlock(x, y, z);
            }
        };

        float[][] angles = {{0f, 0f}, {22.5f, -18f}, {-35f, 12f}, {135f, -5f}};
        for (float[] ang : angles) {
            AzyServerPovSynthesizer.SynthesizedPovFrame fFast = AzyServerPovSynthesizer.renderScene(
                    fastWorld, List.of(), 0.5, 65.62, 0.5, ang[0], ang[1], 78f, 48.0,
                    320, 180, 0.90f, 6000L, 0f, 0f, "minecraft:overworld");
            AzyServerPovSynthesizer.SynthesizedPovFrame fSlow = AzyServerPovSynthesizer.renderScene(
                    stepByStepWorld, List.of(), 0.5, 65.62, 0.5, ang[0], ang[1], 78f, 48.0,
                    320, 180, 0.90f, 6000L, 0f, 0f, "minecraft:overworld");

            assertEquals(fSlow.crosshair().blockId(), fFast.crosshair().blockId());
            assertEquals(fSlow.crosshair().behindGlassBlockId(), fFast.crosshair().behindGlassBlockId());
            assertEquals(fSlow.crosshair().distance(), fFast.crosshair().distance(), 1e-4);
            assertArrayEquals(fSlow.jpegBytes(), fFast.jpegBytes(),
                    "Section-skipping DDA must match step-by-step DDA byte-for-byte at yaw="
                            + ang[0] + ", pitch=" + ang[1]);
        }
    }

    @Test
    void offTickBoundedLowPriorityDaemonExecutorOffloadsJpegPngAndRenderScene() throws Exception {
        ThreadPoolExecutor exec = AzyServerPovSynthesizer.encodeExecutor();
        assertNotNull(exec);
        assertTrue(exec.allowsCoreThreadTimeOut(), "Encode executor should allow idle core thread timeout");
        int queueCap = exec.getQueue().size() + exec.getQueue().remainingCapacity();
        assertEquals(AzyServerPovSynthesizer.ENCODE_EXECUTOR_QUEUE_CAPACITY, queueCap,
                "Encode executor must use a strictly bounded queue");

        // Verify worker thread is daemon, low priority, and off the calling thread.
        AtomicReference<Thread> workerRef = new AtomicReference<>();
        CompletableFuture<Void> probe = CompletableFuture.runAsync(() -> workerRef.set(Thread.currentThread()), exec);
        probe.get(5, TimeUnit.SECONDS);
        Thread worker = workerRef.get();
        assertNotNull(worker);
        assertTrue(worker.isDaemon(), "POV encoder threads must be daemon threads");
        assertTrue(worker.getPriority() <= Thread.NORM_PRIORITY - 2,
                "POV encoder threads must be low priority, got " + worker.getPriority());
        assertTrue(worker.getName().startsWith("OalgoMind-POV-Encode-"),
                "Unexpected worker name: " + worker.getName());
        assertFalse(worker == Thread.currentThread(), "Must execute off the caller thread");

        int w = 160;
        int h = 90;
        int[] px = new int[w * h];
        for (int i = 0; i < px.length; i++) {
            px[i] = ((i * 5) & 0xFF) << 16 | ((i * 3) & 0xFF) << 8 | 0x90;
        }
        byte[] asyncJpg = AzyServerPovSynthesizer.encodeJpegAsync(px, w, h, 0.78f).get(5, TimeUnit.SECONDS);
        assertValidJpeg(asyncJpg, w, h);

        byte[] asyncPng = AzyServerPovSynthesizer.encodePngAsync(px, w, h).get(5, TimeUnit.SECONDS);
        BufferedImage decodedPng = ImageIO.read(new ByteArrayInputStream(asyncPng));
        assertNotNull(decodedPng);
        assertEquals(w, decodedPng.getWidth());
        assertEquals(h, decodedPng.getHeight());

        SyntheticWorld world = buildRealisticTestWorld();
        AzyServerPovSynthesizer.SynthesizedPovFrame asyncFrame = AzyServerPovSynthesizer.renderSceneAsync(
                world, List.of(), 0.5, 65.62, 0.5, 0f, 0f, 78f, 48.0,
                320, 180, 0.78f, 6000L, 0f, 0f, "minecraft:overworld").get(5, TimeUnit.SECONDS);
        assertValidJpeg(asyncFrame.jpegBytes(), 320, 180);
        assertEquals("minecraft:glass", asyncFrame.crosshair().blockId());

        // Verify bounded queue rejects cleanly under overload without hanging futures.
        CountDownLatch hold = new CountDownLatch(1);
        List<CountDownLatch> doneLatches = new ArrayList<>();
        boolean sawRejection = false;
        try {
            int maxFill = exec.getMaximumPoolSize() + AzyServerPovSynthesizer.ENCODE_EXECUTOR_QUEUE_CAPACITY + 4;
            for (int i = 0; i < maxFill; i++) {
                CountDownLatch taskDone = new CountDownLatch(1);
                try {
                    exec.execute(() -> {
                        try {
                            hold.await(5, TimeUnit.SECONDS);
                        } catch (InterruptedException ignored) {
                            Thread.currentThread().interrupt();
                        } finally {
                            taskDone.countDown();
                        }
                    });
                    doneLatches.add(taskDone);
                } catch (RejectedExecutionException rex) {
                    sawRejection = true;
                    break;
                }
            }
            if (!sawRejection) {
                CompletableFuture<byte[]> overflow = AzyServerPovSynthesizer.encodeJpegAsync(px, w, h, 0.78f);
                sawRejection = overflow.isCompletedExceptionally();
            }
            assertTrue(sawRejection, "Bounded encode executor must apply backpressure when queue is full");
        } finally {
            hold.countDown();
            for (CountDownLatch dl : doneLatches) {
                assertTrue(dl.await(5, TimeUnit.SECONDS), "Queued encode worker should drain cleanly");
            }
        }
    }

    @Test
    void steadyStateShadeAndSkyAllocateZeroBytesAndRenderSceneCutsHeapChurn() throws IOException {
        java.lang.management.ThreadMXBean baseMx = ManagementFactory.getThreadMXBean();
        if (!(baseMx instanceof com.sun.management.ThreadMXBean sunMx)
                || !sunMx.isThreadAllocatedMemorySupported()) {
            return;
        }
        if (!sunMx.isThreadAllocatedMemoryEnabled()) {
            sunMx.setThreadAllocatedMemoryEnabled(true);
        }

        String[] blocks = {
                "minecraft:cherry_leaves", "minecraft:grass_block", "minecraft:bricks",
                "minecraft:stone", "minecraft:water", "biomesoplenty:jacaranda_leaves"
        };
        long sink = 0L;
        for (int w = 0; w < 20; w++) {
            for (int i = 0; i < 1000; i++) {
                sink ^= AzyServerPovSynthesizer.shadeBlockRgb(
                        blocks[i % blocks.length], 0x708090, i % 6, (i & 15) / 16.0, ((i >> 4) & 15) / 16.0);
            }
            for (int i = 0; i < 200; i++) {
                sink ^= AzyServerPovSynthesizer.computeSkyRgb(
                        0.1, (i % 100) / 100.0, 0.9, 6000L, 0f, 0f, "minecraft:overworld");
            }
        }
        long before = sunMx.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 10_000; i++) {
            sink ^= AzyServerPovSynthesizer.shadeBlockRgb(
                    blocks[i % blocks.length], 0x708090, i % 6, (i & 15) / 16.0, ((i >> 4) & 15) / 16.0);
        }
        for (int i = 0; i < 2_000; i++) {
            sink ^= AzyServerPovSynthesizer.computeSkyRgb(
                    0.1, (i % 100) / 100.0, 0.9, 6000L, 0f, 0f, "minecraft:overworld");
        }
        long shadeDelta = sunMx.getCurrentThreadAllocatedBytes() - before;
        assertEquals(0L, shadeDelta,
                "Steady-state shadeBlockRgb (10k) + computeSkyRgb (2k) must allocate 0 bytes, got " + shadeDelta);

        // Verify renderScene 320x180 allocates < 48 KB/frame (down from 1.72 MB baseline!).
        SyntheticWorld world = buildRealisticTestWorld();
        for (int i = 0; i < 4; i++) {
            sink ^= AzyServerPovSynthesizer.renderScene(
                    world, List.of(), 0.5, 65.62, 0.5, i * 3f, -2f, 78f, 48.0,
                    320, 180, 0.78f, 6000L, 0f, 0f, "minecraft:overworld").jpegBytes().length;
        }
        long rBefore = sunMx.getCurrentThreadAllocatedBytes();
        int frames = 4;
        for (int i = 0; i < frames; i++) {
            sink ^= AzyServerPovSynthesizer.renderScene(
                    world, List.of(), 0.5, 65.62, 0.5, i * 3f, -2f, 78f, 48.0,
                    320, 180, 0.78f, 6000L, 0f, 0f, "minecraft:overworld").jpegBytes().length;
        }
        long perFrameBytes = (sunMx.getCurrentThreadAllocatedBytes() - rBefore) / frames;
        assertTrue(perFrameBytes < 48_000L,
                "320x180 renderScene calling-thread alloc should be < 48 KB/frame, got " + perFrameBytes + " B");
        assertTrue(sink != Long.MIN_VALUE);
    }

    // =========================================================================
    // Test helpers & synthetic 3D voxel scene
    // =========================================================================

    private static SyntheticWorld buildRealisticTestWorld() {
        SyntheticWorld w = new SyntheticWorld();
        AzyServerPovSynthesizer.VoxelMaterial grass =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:grass_block", 0x5CA83C, 0);
        AzyServerPovSynthesizer.VoxelMaterial glass =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:glass", 0, 0);
        AzyServerPovSynthesizer.VoxelMaterial oakPlanks =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:oak_planks", 0xB89056, 0);
        AzyServerPovSynthesizer.VoxelMaterial stoneBricks =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:stone_bricks", 0x7A7E84, 0);
        AzyServerPovSynthesizer.VoxelMaterial cherryLeaves =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:cherry_leaves", 0xF299BC, 0);
        AzyServerPovSynthesizer.VoxelMaterial cherryLog =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:cherry_log", 0x4A2B36, 0);
        AzyServerPovSynthesizer.VoxelMaterial jacaranda =
                AzyServerPovSynthesizer.classifyBlockMaterial("biomesoplenty:jacaranda_leaves", 0x9E6FD8, 0);
        AzyServerPovSynthesizer.VoxelMaterial water =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:water", 0x2B74D8, 0);
        AzyServerPovSynthesizer.VoxelMaterial glowstone =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:glowstone", 0xF6D262, 15);

        // Flat outdoor grass ground y=63 from -16..16, z=-4..24
        for (int x = -16; x <= 16; x++) {
            for (int z = -4; z <= 24; z++) {
                w.set(x, 63, z, grass);
            }
        }
        // Pond on the right
        for (int x = -9; x <= -5; x++) {
            for (int z = 7; z <= 12; z++) {
                w.set(x, 63, z, water);
            }
        }
        // Cottage front wall with wide glass window at z=4
        for (int x = -2; x <= 3; x++) {
            w.set(x, 64, 4, oakPlanks);
            w.set(x, 65, 4, glass);
            w.set(x, 66, 4, glass);
            w.set(x, 67, 4, oakPlanks);
        }
        // Solid stone brick wall on right (x=-6..-2, z=5) to test entity occlusion.
        for (int x = -6; x <= -2; x++) {
            for (int y = 64; y <= 67; y++) {
                w.set(x, y, 5, stoneBricks);
            }
        }
        // Glowstone lamp post
        w.set(3, 66, 3, glowstone);

        // Cherry tree directly ahead behind the glass window at (0, 64..68, 11)
        for (int y = 64; y <= 66; y++) {
            w.set(0, y, 11, cherryLog);
        }
        for (int dx = -2; dx <= 2; dx++) {
            for (int dz = -2; dz <= 2; dz++) {
                for (int y = 65; y <= 68; y++) {
                    if (Math.abs(dx) + Math.abs(dz) <= 3) {
                        w.set(dx, y, 11 + dz, cherryLeaves);
                    }
                }
            }
        }
        // Jacaranda purple tree to the left at (6, 65..68, 13)
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) {
                for (int y = 65; y <= 68; y++) {
                    w.set(6 + dx, y, 13 + dz, jacaranda);
                }
            }
        }
        return w;
    }

    private static final class SyntheticWorld implements AzyServerPovSynthesizer.VoxelWorld {
        private static final int HALF_XZ = 48;
        private static final int SPAN_XZ = HALF_XZ * 2 + 1;
        private static final int HEIGHT_Y = 128;
        private static final AzyServerPovSynthesizer.VoxelMaterial AIR =
                AzyServerPovSynthesizer.classifyBlockMaterial("minecraft:air", 0, 0);
        private final AzyServerPovSynthesizer.VoxelMaterial[] grid =
                new AzyServerPovSynthesizer.VoxelMaterial[SPAN_XZ * SPAN_XZ * HEIGHT_Y];
        private final boolean[] sectionNonEmpty = new boolean[8];

        void set(int x, int y, int z, AzyServerPovSynthesizer.VoxelMaterial mat) {
            if (x < -HALF_XZ || x > HALF_XZ || z < -HALF_XZ || z > HALF_XZ || y < 0 || y >= HEIGHT_Y) {
                return;
            }
            int idx = ((y * SPAN_XZ) + (z + HALF_XZ)) * SPAN_XZ + (x + HALF_XZ);
            grid[idx] = mat;
            if (mat != null && !mat.isAir()) {
                sectionNonEmpty[y >> 4] = true;
            }
        }

        @Override
        public int minY() {
            return 0;
        }

        @Override
        public int maxY() {
            return HEIGHT_Y;
        }

        @Override
        public boolean isSectionAir(int x, int y, int z) {
            if (x < -HALF_XZ || x > HALF_XZ || z < -HALF_XZ || z > HALF_XZ) {
                return false;
            }
            int sy = y >> 4;
            return sy >= 0 && sy < sectionNonEmpty.length && !sectionNonEmpty[sy];
        }

        @Override
        public AzyServerPovSynthesizer.VoxelMaterial sampleBlock(int x, int y, int z) {
            if (x < -HALF_XZ || x > HALF_XZ || z < -HALF_XZ || z > HALF_XZ) {
                return null;
            }
            if (y < 0 || y >= HEIGHT_Y) {
                return AIR;
            }
            int idx = ((y * SPAN_XZ) + (z + HALF_XZ)) * SPAN_XZ + (x + HALF_XZ);
            AzyServerPovSynthesizer.VoxelMaterial m = grid[idx];
            return m != null ? m : AIR;
        }
    }

    private static void assertValidJpeg(byte[] bytes, int expectedW, int expectedH) throws IOException {
        assertNotNull(bytes);
        assertTrue(bytes.length > 100, "JPEG output should be non-trivial, got " + bytes.length + " bytes");
        assertEquals((byte) 0xFF, bytes[0], "JPEG must start with 0xFF");
        assertEquals((byte) 0xD8, bytes[1], "JPEG must start with SOI 0xFF 0xD8");
        assertEquals((byte) 0xFF, bytes[bytes.length - 2], "JPEG must end with 0xFF");
        assertEquals((byte) 0xD9, bytes[bytes.length - 1], "JPEG must end with EOI 0xFF 0xD9");

        BufferedImage decoded = ImageIO.read(new ByteArrayInputStream(bytes));
        assertNotNull(decoded, "ImageIO must decode our synthesized JPEG");
        assertEquals(expectedW, decoded.getWidth());
        assertEquals(expectedH, decoded.getHeight());
    }

    private static void assertUnitVector(double[] v) {
        assertEquals(3, v.length);
        double len = Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        assertEquals(1.0, len, 1e-6, "Ray direction must be unit-length");
    }

    private static int red(int rgb) {
        return (rgb >> 16) & 0xFF;
    }

    private static int green(int rgb) {
        return (rgb >> 8) & 0xFF;
    }

    private static int blue(int rgb) {
        return rgb & 0xFF;
    }

    private static double computePsnr(int[] expectedRgb, BufferedImage decoded, int w, int h) {
        assertNotNull(decoded);
        assertEquals(w, decoded.getWidth());
        assertEquals(h, decoded.getHeight());
        double sse = 0.0;
        for (int y = 0; y < h; y++) {
            int row = y * w;
            for (int x = 0; x < w; x++) {
                int exp = expectedRgb[row + x];
                int got = decoded.getRGB(x, y);
                int dr = red(exp) - red(got);
                int dg = green(exp) - green(got);
                int db = blue(exp) - blue(got);
                sse += dr * dr + dg * dg + db * db;
            }
        }
        double mse = sse / (3.0 * w * h);
        if (mse <= 1e-9) {
            return 99.0;
        }
        return 10.0 * Math.log10((255.0 * 255.0) / mse);
    }

    private static double luminance(int rgb) {
        return 0.299 * red(rgb) + 0.587 * green(rgb) + 0.114 * blue(rgb);
    }
}
