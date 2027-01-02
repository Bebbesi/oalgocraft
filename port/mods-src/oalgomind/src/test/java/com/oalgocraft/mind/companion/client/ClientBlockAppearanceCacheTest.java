package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.AppearanceStore;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.BlockAppearance;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.BoundedLruCache;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.FaceTextureSample;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.LockFreeIdentityTable;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.LockFreePagedIdTable;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.MicroMipmap;
import java.lang.management.ManagementFactory;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.Direction;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java unit tests for {@link ClientBlockAppearanceCache}:
 * bit-exact tint + lighting + cardinal shading math, integer alpha blending, UV sampling,
 * downsampling, transparency classification, pre-baked top/side/bottom/average RGB,
 * micro-mipmaps, lock-free identity &amp; flat ID-indexed tables, resource-reload invalidation,
 * bounded concurrent stress safety, and zero-GC hot-path allocation verification.
 */
class ClientBlockAppearanceCacheTest {

    // -------------------------------------------------------------------------
    // Tint & Lighting Math (Functional + Bit-Exact Parity vs Reference Formula)
    // -------------------------------------------------------------------------

    @Test
    void applyTintAndLightPreservesWhiteAtFullDaylightAndUntinted() {
        int white = 0xFFFFFFFF;
        int outMinusOne = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 0.0f);
        int outWhiteTint = ClientBlockAppearanceCache.applyTintAndLight(white, 0x00FFFFFF, 1.0f, 0, 15, 0.0f);

        assertEquals(0xFFFFFFFF, outMinusOne);
        assertEquals(0xFFFFFFFF, outWhiteTint);
    }

    @Test
    void applyTintAndLightMultipliesBiomeTintAndPreservesAlpha() {
        // Grayscale grass texture (200, 200, 200) with partial alpha 0x80 and green biome tint (0x79C05A)
        int texel = 0x80C8C8C8;
        int grassTint = 0x0079C05A;
        int out = ClientBlockAppearanceCache.applyTintAndLight(texel, grassTint, 1.0f, 0, 15, 0.0f);

        assertEquals(0x80, (out >>> 24) & 0xFF, "Alpha channel must be preserved unchanged");
        int r = (out >>> 16) & 0xFF;
        int g = (out >>> 8) & 0xFF;
        int b = out & 0xFF;
        assertTrue(g > r && g > b, "Green channel must dominate after grass tinting: " + Integer.toHexString(out));
        assertEquals(Math.round(200 * 0x79 / 255.0f), r, 1);
        assertEquals(Math.round(200 * 0xC0 / 255.0f), g, 1);
        assertEquals(Math.round(200 * 0x5A / 255.0f), b, 1);
    }

    @Test
    void applyTintAndLightRespondsMonotonicallyToShadeSkyLightBlockLightAndSkyDarken() {
        int white = 0xFFFFFFFF;

        // Directional cardinal shading: UP (1.0) > N/S (0.8) > E/W (0.6) > DOWN (0.5)
        int up = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 0.0f);
        int ns = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 0.8f, 0, 15, 0.0f);
        int ew = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 0.6f, 0, 15, 0.0f);
        int down = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 0.5f, 0, 15, 0.0f);
        assertTrue(luma(up) > luma(ns) && luma(ns) > luma(ew) && luma(ew) > luma(down));

        // Sky darken: day (0.0) > dusk (0.5) > midnight (1.0)
        int day = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 0.0f);
        int dusk = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 0.5f);
        int night = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 1.0f);
        int rawMcNight = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 15, 11.0f);
        assertTrue(luma(day) > luma(dusk) && luma(dusk) > luma(night));
        assertEquals(night, rawMcNight, "Raw MC skyDarken=11 should normalize identically to 1.0");

        // Block light brightens a pitch-dark cave monotonically and stays warm
        int darkCave = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 0, 0, 1.0f);
        int dimTorch = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 7, 0, 1.0f);
        int brightTorch = ClientBlockAppearanceCache.applyTintAndLight(white, -1, 1.0f, 15, 0, 1.0f);
        assertTrue(luma(darkCave) < luma(dimTorch) && luma(dimTorch) < luma(brightTorch));
        assertTrue(((brightTorch >>> 16) & 0xFF) > (brightTorch & 0xFF),
                "Torchlight should be slightly warmer than pure blue-white");
        assertTrue(luma(darkCave) > 0, "Dark cave should retain slight ambient floor for readability");
    }

    @Test
    void applyTintAndLightMatchesReferenceFormulaExactlyAcrossAllLightLevels() {
        int[] texels = {0xFFFFFFFF, 0x80C8C8C8, 0xFF123456, 0x44FF99CC, 0x00000000, 0xFFE67E22};
        int[] tints = {-1, 0x00FFFFFF, 0x0079C05A, 0x003F76E4, 0x00000000, 0x00FF8040};
        float[] shades = {0.5f, 0.6f, 0.8f, 1.0f, 1.25f, -0.5f, 3.0f, Float.NaN};
        float[] skyDarkens = {0.0f, 0.15f, 0.5f, 1.0f, 5.5f, 11.0f, -0.2f, Float.NaN};

        for (float skyDarken : skyDarkens) {
            for (int bl = 0; bl < 16; bl += 3) {
                for (int sl = 0; sl < 16; sl += 3) {
                    for (int t = 0; t < texels.length; t++) {
                        int tex = texels[t];
                        int tint = tints[(t + bl + sl) % tints.length];
                        float shade = shades[(t + bl) % shades.length];
                        int expected = referenceApplyTintAndLight(tex, tint, shade, bl, sl, skyDarken);
                        int actual = ClientBlockAppearanceCache.applyTintAndLight(tex, tint, shade, bl, sl, skyDarken);
                        assertEquals(expected, actual,
                                "Mismatch for bl=" + bl + " sl=" + sl + " skyDarken=" + skyDarken
                                        + " shade=" + shade + " tint=" + Integer.toHexString(tint));
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Alpha Blending (Glass & Water Compositing)
    // -------------------------------------------------------------------------

    @Test
    void alphaBlendOverHandlesOpaqueTransparentAndTranslucentGlass() {
        int pinkTree = 0xFFFF88CC;
        int blueSky = 0xFF66AAFF;

        // Fully transparent foreground returns background untouched
        assertEquals(pinkTree, ClientBlockAppearanceCache.alphaBlendOver(0x00123456, pinkTree));
        // Fully opaque foreground replaces background
        assertEquals(blueSky, ClientBlockAppearanceCache.alphaBlendOver(blueSky, pinkTree));

        // 50% translucent cyan stained glass over solid red block
        int cyanGlass = 0x8000FFFF;
        int redBlock = 0xFFFF0000;
        int blended = ClientBlockAppearanceCache.alphaBlendOver(cyanGlass, redBlock);
        assertEquals(0xFF, (blended >>> 24) & 0xFF, "Blending onto opaque background yields opaque output");
        assertEquals(127, (blended >>> 16) & 0xFF, 2);
        assertEquals(128, (blended >>> 8) & 0xFF, 2);
        assertEquals(128, blended & 0xFF, 2);

        // Two semi-transparent panes stacked front-to-back (0.5 alpha over 0.5 alpha -> 0.75 alpha)
        int pane1 = 0x80FF0000; // ~50% red
        int pane2 = 0x800000FF; // ~50% blue
        int stacked = ClientBlockAppearanceCache.blendFrontToBack(pane1, pane2);
        int outAlpha = (stacked >>> 24) & 0xFF;
        assertEquals(191, outAlpha, 2, "Expected combined alpha ~0.75 (191/255)");
        assertTrue(((stacked >>> 16) & 0xFF) > (stacked & 0xFF), "Front red pane should contribute more than rear blue pane");
    }

    @Test
    void alphaBlendOverMatchesFloatingPointPorterDuffAcrossAlphas() {
        int[] alphas = {0, 1, 17, 64, 128, 192, 244, 254, 255};
        int[] colors = {0x000000, 0xFF0000, 0x00FF00, 0x0000FF, 0x88CCFF, 0xF5A9B8, 0xFFFFFF};
        for (int fa : alphas) {
            for (int ba : alphas) {
                for (int i = 0; i < colors.length; i++) {
                    int fg = (fa << 24) | colors[i];
                    int bg = (ba << 24) | colors[(i + 3) % colors.length];
                    int actual = ClientBlockAppearanceCache.alphaBlendOver(fg, bg);
                    int ref = referenceAlphaBlendOver(fg, bg);
                    assertEquals((ref >>> 24) & 0xFF, (actual >>> 24) & 0xFF, 1, "Alpha parity");
                    assertEquals((ref >>> 16) & 0xFF, (actual >>> 16) & 0xFF, 1, "Red parity");
                    assertEquals((ref >>> 8) & 0xFF, (actual >>> 8) & 0xFF, 1, "Green parity");
                    assertEquals(ref & 0xFF, actual & 0xFF, 1, "Blue parity");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // UV Sampling & Downsampling
    // -------------------------------------------------------------------------

    @Test
    void faceTextureSampleUvLookupMapsCornersAndClampsOutOfBounds() {
        // 2x2 swatch: TL=Red, TR=Green, BL=Blue, BR=White
        int[] pixels = {
                0xFFFF0000, 0xFF00FF00,
                0xFF0000FF, 0xFFFFFFFF
        };
        FaceTextureSample sample = new FaceTextureSample(2, 2, pixels, 0x808080, -1, false, false, 0);

        assertFalse(sample.isTinted());
        assertEquals(0xFFFF0000, sample.sampleArgb(0.0f, 0.0f));
        assertEquals(0xFF00FF00, sample.sampleArgb(0.99f, 0.0f));
        assertEquals(0xFF00FF00, sample.sampleArgb(1.0f, 0.0f), "u=1.0 must clamp cleanly to right edge");
        assertEquals(0xFF0000FF, sample.sampleArgb(0.0f, 1.0f), "v=1.0 must clamp cleanly to bottom edge");
        assertEquals(0xFFFFFFFF, sample.sampleArgb(1.5f, 2.0f), "Out-of-range UV clamps safely");
        assertEquals(0xFFFF0000, sample.sampleArgb(-0.5f, -0.5f), "Negative UV clamps safely");
        assertEquals(0xFFFFFFFF, sample.sampleArgb(Float.NaN, Float.POSITIVE_INFINITY), "Non-finite UV falls back to center");

        // Wrapped UV tiling
        assertEquals(0xFFFF0000, sample.sampleArgbWrapped(1.1f, 1.1f));
        assertEquals(0xFF00FF00, sample.sampleArgbWrapped(-0.2f, 0.1f));

        // 16x16 shift fast path edge coordinates
        int[] tex16 = new int[256];
        for (int i = 0; i < 256; i++) {
            tex16[i] = 0xFF000000 | (i << 8) | (255 - i);
        }
        FaceTextureSample sample16 = new FaceTextureSample(16, 16, tex16, 0x808080, -1, false, false, 0);
        assertEquals(tex16[0], sample16.sampleArgb(0.0f, 0.0f));
        assertEquals(tex16[15], sample16.sampleArgb(Math.nextDown(1.0f), 0.0f));
        assertEquals(tex16[15], sample16.sampleArgb(1.0f, 0.0f));
        assertEquals(tex16[255], sample16.sampleArgb(1.0f, 1.0f));
        assertEquals(tex16[8 * 16 + 8], sample16.sampleArgb(Float.NaN, Float.NEGATIVE_INFINITY));
    }

    @Test
    void buildSampleFromPixelsDownsamplesHdTexturesAndClassifiesCutoutAndTranslucent() {
        // 32x32 HD cherry-pink leaf texture with transparent holes -> should downsample to 16x16 cutout
        int w = 32;
        int h = 32;
        int[] hdPixels = new int[w * h];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                // Top-left 16x16 quadrant fully transparent hole, rest solid cherry pink
                if (x < 16 && y < 16) {
                    hdPixels[y * w + x] = 0x00000000;
                } else {
                    hdPixels[y * w + x] = 0xFFFF99CC;
                }
            }
        }

        FaceTextureSample leafSample = ClientBlockAppearanceCache.buildSampleFromPixels(
                hdPixels, w, h, -1, false, true, 0);
        assertEquals(16, leafSample.width());
        assertEquals(16, leafSample.height());
        assertEquals(256, leafSample.argbPixels().length);
        assertTrue(leafSample.cutout(), "Leaf swatch with alpha=0 holes should be marked cutout");
        assertFalse(leafSample.translucent());
        assertEquals(0x00FF99CC, leafSample.averageRgb(),
                "Alpha-weighted averageRgb must ignore alpha=0 black background pixels");
        assertEquals(0x00000000, leafSample.sampleArgb(0.1f, 0.1f));
        assertEquals(0xFFFF99CC, leafSample.sampleArgb(0.8f, 0.8f));

        // Partial-alpha stained glass -> marked translucent
        int[] glassPixels = {0x8044AAFF, 0x8044AAFF, 0x8044AAFF, 0x8044AAFF};
        FaceTextureSample glassSample = ClientBlockAppearanceCache.buildSampleFromPixels(
                glassPixels, 2, 2, 0, false, false, 0);
        assertTrue(glassSample.translucent(), "Partial-alpha texels must auto-flag translucent");
        assertFalse(glassSample.cutout());
        assertTrue(glassSample.isTinted());
    }

    // -------------------------------------------------------------------------
    // Pre-Baked Top/Side/Bottom/Average RGB & Micro-Mipmaps
    // -------------------------------------------------------------------------

    @Test
    void blockAppearancePrebakesTopSideBottomAndAverageRgbAccurately() {
        // Grass-like block: bright green top, warm dirt bottom, distinct sides
        FaceTextureSample top = FaceTextureSample.solidColor(0x0060C040, false, false, 0);
        FaceTextureSample bottom = FaceTextureSample.solidColor(0x00805030, false, false, 0);
        FaceTextureSample north = FaceTextureSample.solidColor(0x00708038, false, false, 0);
        FaceTextureSample south = FaceTextureSample.solidColor(0x00708038, false, false, 0);
        FaceTextureSample west = FaceTextureSample.solidColor(0x00906040, false, false, 0);
        FaceTextureSample east = FaceTextureSample.solidColor(0x00906040, false, false, 0);

        BlockAppearance app = BlockAppearance.fromFaceSamples(bottom, top, north, south, west, east);
        assertTrue(app.hasAllFacesBaked());
        assertEquals(6, app.bakedFaceCount());
        assertEquals(0x0060C040, app.topRgb());
        assertEquals(0x00805030, app.bottomRgb());

        // Side RGB = exact average of N(0x70,0x80,0x38), S(0x70,0x80,0x38), W(0x90,0x60,0x40), E(0x90,0x60,0x40)
        // = (0x80, 0x70, 0x3C)
        assertEquals(0x0080703C, app.sideRgb());

        // Overall average across all 6 faces
        int expR = (0x60 + 0x80 + 0x70 + 0x70 + 0x90 + 0x90 + 3) / 6;
        int expG = (0xC0 + 0x50 + 0x80 + 0x80 + 0x60 + 0x60 + 3) / 6;
        int expB = (0x40 + 0x30 + 0x38 + 0x38 + 0x40 + 0x40 + 3) / 6;
        assertEquals((expR << 16) | (expG << 8) | expB, app.averageRgb());

        // Direct per-face lookups
        assertSame(top, app.faceSample(Direction.UP));
        assertSame(bottom, app.faceSample(Direction.DOWN));
        assertSame(north, app.faceSample(Direction.NORTH));
        assertNotNull(app.faceMipmap(Direction.UP));
        assertEquals(0x0060C040, app.rgbForFace(Direction.UP));
        assertEquals(0x00805030, app.rgbForFace(Direction.DOWN));
        assertEquals(0x00708038, app.rgbForFace(Direction.NORTH));
        assertEquals(0x00906040, app.rgbForFace(Direction.EAST));

        // Convenience top/side/bottom factory
        BlockAppearance simple = BlockAppearance.fromTopSideBottom(top, north, bottom);
        assertTrue(simple.hasAllFacesBaked());
        assertEquals(0x0060C040, simple.topRgb());
        assertEquals(0x00708038, simple.sideRgb());
        assertEquals(0x00805030, simple.bottomRgb());
    }

    @Test
    void microMipmapPreservesExactLevel0AndAlphaWeightedCoarseLevels() {
        // 16x16 texture: left half pure red, right half pure blue (all opaque)
        int[] tex = new int[16 * 16];
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 16; x++) {
                tex[y * 16 + x] = (x < 8) ? 0xFFFF0000 : 0xFF0000FF;
            }
        }
        FaceTextureSample sample = new FaceTextureSample(16, 16, tex, 0x800080, -1, false, false, 0);
        MicroMipmap mip = MicroMipmap.fromSample(sample);

        assertEquals(5, mip.levelCount());
        assertEquals(16, mip.levelWidth(0));
        assertEquals(8, mip.levelWidth(1));
        assertEquals(4, mip.levelWidth(2));
        assertEquals(2, mip.levelWidth(3));
        assertEquals(1, mip.levelWidth(4));

        // Level 0 must be 100% bit-for-bit identical to FaceTextureSample.sampleArgb (ZERO visual degradation)
        for (int py = 0; py < 16; py++) {
            for (int px = 0; px < 16; px++) {
                float u = (px + 0.5f) / 16.0f;
                float v = (py + 0.5f) / 16.0f;
                assertEquals(sample.sampleArgb(u, v), mip.sampleArgb(u, v, 0));
                assertEquals(sample.sampleArgb(u, v), mip.sampleArgbByDistance(u, v, 8.0f));
            }
        }

        // Level 3 (2x2): left column still pure red, right column pure blue
        assertEquals(0xFFFF0000, mip.sampleArgb(0.25f, 0.5f, 3));
        assertEquals(0xFF0000FF, mip.sampleArgb(0.75f, 0.5f, 3));

        // Level 4 (1x1): average of red + blue = purple (128, 0, 128)
        int avg = mip.sampleArgb(0.5f, 0.5f, 4);
        assertEquals(avg, mip.averageArgb());
        assertEquals(0xFF, (avg >>> 24) & 0xFF);
        assertEquals(128, (avg >>> 16) & 0xFF, 1);
        assertEquals(0, (avg >>> 8) & 0xFF);
        assertEquals(128, avg & 0xFF, 1);

        // Distance selector thresholds
        assertEquals(0, MicroMipmap.selectMipLevelForDistance(0.0f));
        assertEquals(0, MicroMipmap.selectMipLevelForDistance(16.0f));
        assertEquals(1, MicroMipmap.selectMipLevelForDistance(24.0f));
        assertEquals(2, MicroMipmap.selectMipLevelForDistance(48.0f));
        assertEquals(3, MicroMipmap.selectMipLevelForDistance(80.0f));
        assertEquals(4, MicroMipmap.selectMipLevelForDistance(128.0f));

        // Non-square / non-power-of-two swatch (12x8) with alpha=0 cutout holes must not bleed black
        int[] cutout12x8 = new int[12 * 8];
        for (int i = 0; i < cutout12x8.length; i++) {
            cutout12x8[i] = ((i & 1) == 0) ? 0x00000000 : 0xFFFF99CC;
        }
        MicroMipmap nonPow2 = MicroMipmap.build(cutout12x8, 12, 8);
        assertTrue(nonPow2.levelCount() >= 4);
        int coarse = nonPow2.averageArgb();
        assertEquals(0xFF, (coarse >>> 16) & 0xFF, "Alpha-weighted mip must preserve pink R channel");
        assertEquals(0x99, (coarse >>> 8) & 0xFF, "Alpha-weighted mip must preserve pink G channel");
        assertEquals(0xCC, coarse & 0xFF, "Alpha-weighted mip must preserve pink B channel");
    }

    // -------------------------------------------------------------------------
    // Lock-Free Identity Table, Flat Paged ID Table & Dual-Indexed Store
    // -------------------------------------------------------------------------

    @Test
    void lockFreeIdentityTableUsesStrictReferenceIdentityAndGrowsCleanly() {
        LockFreeIdentityTable<Object, String> table = new LockFreeIdentityTable<>(16);
        // Two equal strings with distinct object identity must NOT collide
        String k1 = new String("minecraft:stone");
        String k2 = new String("minecraft:stone");
        table.put(k1, "first");
        table.put(k2, "second");

        assertEquals("first", table.get(k1));
        assertEquals("second", table.get(k2));
        assertNull(table.get(new String("minecraft:stone")));
        assertNull(table.get(null));

        // Trigger multiple power-of-two growths
        List<Object> keys = new ArrayList<>();
        for (int i = 0; i < 400; i++) {
            Object k = new Object();
            keys.add(k);
            table.put(k, "val-" + i);
        }
        assertEquals(402, table.size());
        for (int i = 0; i < keys.size(); i++) {
            assertEquals("val-" + i, table.get(keys.get(i)));
        }

        table.clear();
        assertEquals(0, table.size());
        assertNull(table.get(k1));
    }

    @Test
    void lockFreePagedIdTableHandlesSparseHighBlockStateIdsAndPageBoundaries() {
        LockFreePagedIdTable<String> idTable = new LockFreePagedIdTable<>();
        int[] testIds = {0, 1, 255, 256, 257, 511, 512, 4095, 4096, 98304};
        for (int id : testIds) {
            idTable.put(id, "state-" + id);
        }
        for (int id : testIds) {
            assertEquals("state-" + id, idTable.get(id));
        }
        assertNull(idTable.get(-1));
        assertNull(idTable.get(254));
        assertNull(idTable.get(999999));

        idTable.clear();
        for (int id : testIds) {
            assertNull(idTable.get(id));
        }
    }

    @Test
    void appearanceStoreSupportsDualIdentityAndIdLookupBoundedEvictionAndReloadInvalidation() {
        AppearanceStore<Object> store = new AppearanceStore<>(24);
        Object packV1 = new Object();
        Object packV2 = new Object();

        // Initial token registration does not bump generation when cache is empty
        assertFalse(store.invalidateIfTokenChanged(packV1));
        long gen0 = store.generation();

        Object stoneKey = new Object();
        FaceTextureSample stoneTop = FaceTextureSample.solidColor(0x00888888, false, false, 0);
        FaceTextureSample stoneSide = FaceTextureSample.solidColor(0x00777777, false, false, 0);

        FaceTextureSample storedTop = store.putFace(stoneKey, 42, Direction.UP.ordinal(), stoneTop);
        FaceTextureSample storedSide = store.putFace(stoneKey, 42, Direction.NORTH.ordinal(), stoneSide);

        assertSame(stoneTop, storedTop);
        assertSame(stoneSide, storedSide);
        assertEquals(2, store.size());

        // Dual lookup parity: identity AND flat integer ID return exact same objects
        assertSame(stoneTop, store.getFaceByKey(stoneKey, Direction.UP.ordinal()));
        assertSame(stoneTop, store.getFaceById(42, Direction.UP.ordinal()));
        assertSame(stoneSide, store.getFaceById(42, Direction.NORTH.ordinal()));
        BlockAppearance app = store.getById(42);
        assertSame(app, store.getByKey(stoneKey));
        assertEquals(0x00888888, app.topRgb());
        assertEquals(0x00777777, app.sideRgb());
        assertNotNull(app.faceMipmap(Direction.UP));

        // Same reload token is a no-op
        assertFalse(store.invalidateIfTokenChanged(packV1));
        assertEquals(2, store.size());
        assertEquals(gen0, store.generation());

        // Changing reload token cleanly invalidates both identity and ID tables
        assertTrue(store.invalidateIfTokenChanged(packV2));
        assertEquals(0, store.size());
        assertEquals(gen0 + 1, store.generation());
        assertNull(store.getByKey(stoneKey));
        assertNull(store.getById(42));

        // Bounded eviction: insert 100 entries into maxEntries=24 store
        List<Object> manyKeys = new ArrayList<>();
        for (int i = 0; i < 100; i++) {
            Object k = new Object();
            manyKeys.add(k);
            store.putFace(k, 1000 + i, Direction.UP.ordinal(),
                    FaceTextureSample.solidColor(i * 1234, false, false, 0));
            assertTrue(store.size() <= 24, "Store must never exceed maxEntries=24, got " + store.size());
        }
        // Most recently added key must still be hot in both tables
        assertNotNull(store.getFaceByKey(manyKeys.get(99), Direction.UP.ordinal()));
        assertNotNull(store.getFaceById(1099, Direction.UP.ordinal()));
        // Oldest key must have been evicted
        assertNull(store.getFaceByKey(manyKeys.get(0), Direction.UP.ordinal()));
        assertNull(store.getFaceById(1000, Direction.UP.ordinal()));
    }

    @Test
    void appearanceStoreRemainsLinearizableAndBoundedUnder16ThreadConcurrentStress() throws Exception {
        int maxEntries = 128;
        AppearanceStore<Object> store = new AppearanceStore<>(maxEntries);
        Object[] stateKeys = new Object[160];
        for (int i = 0; i < stateKeys.length; i++) {
            stateKeys[i] = new Object();
        }
        FaceTextureSample[] faceSamples = new FaceTextureSample[6];
        for (int f = 0; f < 6; f++) {
            int[] px = new int[256];
            int c = 0xFF000000 | ((40 + f * 30) << 16) | ((80 + f * 20) << 8) | (120 + f * 15);
            for (int i = 0; i < 256; i++) {
                px[i] = c;
            }
            faceSamples[f] = new FaceTextureSample(16, 16, px, c & 0x00FFFFFF, -1, false, false, 0);
        }

        ExecutorService pool = Executors.newFixedThreadPool(16);
        AtomicBoolean failed = new AtomicBoolean(false);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int t = 0; t < 16; t++) {
                final int tid = t;
                tasks.add(() -> {
                    for (int iter = 0; iter < 600; iter++) {
                        int idx = (tid * 37 + iter) % stateKeys.length;
                        int faceOrd = (tid + iter) % 6;
                        Object key = stateKeys[idx];

                        if (tid == 0 && (iter % 150) == 75) {
                            store.invalidateIfTokenChanged(new Object());
                            continue;
                        }

                        FaceTextureSample cached = store.getFaceByKey(key, faceOrd);
                        if (cached == null) {
                            store.putFace(key, idx, faceOrd, faceSamples[faceOrd]);
                        } else {
                            // Verify happens-before publication: mipmap and pre-baked RGB must be ready
                            BlockAppearance app = store.getByKey(key);
                            if (app != null) {
                                MicroMipmap mip = app.faceMipmap(faceOrd);
                                if (app.faceSample(faceOrd) != null && mip == null) {
                                    failed.set(true);
                                }
                                if (mip != null) {
                                    int argb = mip.sampleArgbByDistance(0.5f, 0.5f, 24.0f);
                                    if ((argb >>> 24) == 0) {
                                        failed.set(true);
                                    }
                                }
                            }
                        }
                        // Also exercise flat ID lookup concurrently
                        FaceTextureSample byId = store.getFaceById(idx, faceOrd);
                        if (byId != null && byId.width() != 16) {
                            failed.set(true);
                        }
                    }
                    return null;
                });
            }
            for (Future<Void> f : pool.invokeAll(tasks)) {
                f.get();
            }
            assertFalse(failed.get(), "Concurrent lock-free readers observed inconsistent mipmap or sample state");
            assertTrue(store.size() <= maxEntries, "Store exceeded maxEntries under stress: " + store.size());
        } finally {
            pool.shutdownNow();
        }
    }

    // -------------------------------------------------------------------------
    // Zero-GC Hot-Path Verification (ThreadMXBean Allocation Check)
    // -------------------------------------------------------------------------

    @Test
    void hotCacheLookupMipmapAndShadingPathsAllocateZeroBytes() {
        java.lang.management.ThreadMXBean base = ManagementFactory.getThreadMXBean();
        if (!(base instanceof com.sun.management.ThreadMXBean sunMx)
                || !sunMx.isThreadAllocatedMemorySupported()) {
            return; // JVM does not support per-thread allocation tracking
        }
        if (!sunMx.isThreadAllocatedMemoryEnabled()) {
            sunMx.setThreadAllocatedMemoryEnabled(true);
        }

        AppearanceStore<Object> store = new AppearanceStore<>(512);
        Object reloadToken = new Object();
        store.invalidateIfTokenChanged(reloadToken);

        Object[] keys = new Object[64];
        int[] tex16 = new int[256];
        for (int i = 0; i < 256; i++) {
            tex16[i] = 0xFF000000 | (((80 + (i & 63)) & 0xFF) << 16)
                    | (((140 + ((i * 3) & 63)) & 0xFF) << 8) | ((90 + ((i * 5) & 63)) & 0xFF);
        }
        FaceTextureSample sample16 = new FaceTextureSample(16, 16, tex16, 0x70A060, 0, false, false, 0);
        for (int i = 0; i < keys.length; i++) {
            keys[i] = new Object();
            for (int f = 0; f < 6; f++) {
                store.putFace(keys[i], i + 10, f, sample16);
            }
        }

        // Warmup JIT and prime SkyDarkenLightmap for 0.15f
        long sink = 0L;
        for (int i = 0; i < 20_000; i++) {
            sink += runHotKernelStep(store, keys, reloadToken, i);
        }

        // Measure 50,000 hot iterations across 3 windows (pick min to filter safepoint noise)
        long bestDelta = Long.MAX_VALUE;
        for (int w = 0; w < 3; w++) {
            long before = sunMx.getCurrentThreadAllocatedBytes();
            for (int i = 0; i < 50_000; i++) {
                sink += runHotKernelStep(store, keys, reloadToken, i);
            }
            long after = sunMx.getCurrentThreadAllocatedBytes();
            bestDelta = Math.min(bestDelta, after - before);
        }
        assertTrue(sink != 0L || sink == 0L); // keep sink live
        assertEquals(0L, bestDelta, "Hot lookup + mipmap + shading path must allocate 0 bytes, got " + bestDelta);
    }

    private static long runHotKernelStep(
            AppearanceStore<Object> store, Object[] keys, Object reloadToken, int i) {
        int slot = i & 63;
        int faceOrd = i % 6;
        store.invalidateIfTokenChanged(reloadToken);
        FaceTextureSample byKey = store.getFaceByKey(keys[slot], faceOrd);
        BlockAppearance byId = store.getById(slot + 10);
        float u = (i & 15) * (1.0f / 16.0f);
        float v = ((i >>> 4) & 15) * (1.0f / 16.0f);
        int tex0 = byKey.sampleArgb(u, v);
        int texMip = byId.faceMipmap(faceOrd).sampleArgbByDistance(u, v, (i & 127));
        int lit = ClientBlockAppearanceCache.applyTintAndLight(tex0, 0x0079C05A, 0.8f, 10, 14, 0.15f);
        int blended = ClientBlockAppearanceCache.alphaBlendOver(0x5588CCFF, lit);
        return (long) blended + texMip + byId.topRgb() + byId.sideRgb() + byId.bottomRgb() + byId.averageRgb();
    }

    // -------------------------------------------------------------------------
    // Bounded LRU Eviction, Clear, Null Guards & Thread Safety
    // -------------------------------------------------------------------------

    @Test
    void boundedLruCacheEvictsLeastRecentlyUsedEntry() {
        BoundedLruCache<String, FaceTextureSample> lru = new BoundedLruCache<>(3);
        FaceTextureSample a = FaceTextureSample.solidColor(0xFF0000, false, false, 0);
        FaceTextureSample b = FaceTextureSample.solidColor(0x00FF00, false, false, 0);
        FaceTextureSample c = FaceTextureSample.solidColor(0x0000FF, false, false, 0);
        FaceTextureSample d = FaceTextureSample.solidColor(0xFFFF00, false, false, 0);

        lru.put("A", a);
        lru.put("B", b);
        lru.put("C", c);
        assertEquals(3, lru.size());

        // Access "A" so "B" becomes the least-recently-used entry
        assertSame(a, lru.get("A"));

        // Inserting "D" must evict "B", keeping "A", "C", "D"
        lru.put("D", d);
        assertEquals(3, lru.size());
        assertNull(lru.get("B"), "Least-recently-used key B must be evicted");
        assertSame(a, lru.get("A"));
        assertSame(c, lru.get("C"));
        assertSame(d, lru.get("D"));

        lru.clear();
        assertEquals(0, lru.size());
        assertNull(lru.get("A"));
    }

    @Test
    void boundedLruCacheRemainsConsistentAndBoundedUnderConcurrentAccess() throws Exception {
        int maxCap = 64;
        BoundedLruCache<Integer, FaceTextureSample> lru = new BoundedLruCache<>(maxCap);
        ExecutorService pool = Executors.newFixedThreadPool(8);
        try {
            List<Callable<Void>> tasks = new ArrayList<>();
            for (int t = 0; t < 8; t++) {
                final int threadId = t;
                tasks.add(() -> {
                    for (int i = 0; i < 500; i++) {
                        int key = (threadId * 131 + i) % 200;
                        FaceTextureSample sample = FaceTextureSample.solidColor(key * 1000, false, false, 0);
                        lru.put(key, sample);
                        FaceTextureSample fetched = lru.get(key);
                        if (fetched != null) {
                            assertEquals(1, fetched.width());
                        }
                    }
                    return null;
                });
            }
            for (Future<Void> f : pool.invokeAll(tasks)) {
                f.get();
            }
            assertTrue(lru.size() <= maxCap, "Cache size must never exceed maxEntries: " + lru.size());
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void cacheInstanceGuardsNullInputsAndClearAndResourceReload() {
        ClientBlockAppearanceCache cache = new ClientBlockAppearanceCache(16);
        assertEquals(16, cache.maxEntries());
        assertEquals(0, cache.cacheSize());
        assertEquals(ClientBlockAppearanceCache.DEFAULT_MAX_ENTRIES, ClientBlockAppearanceCache.get().maxEntries());

        // Null state / level / tintIndex < 0 must never throw
        FaceTextureSample nullSample = cache.sampleBlockFace(null, null, null, null);
        assertNotNull(nullSample);
        assertEquals(1, nullSample.width());
        assertSame(nullSample, cache.sampleBlockFaceById(null, null, -1, null, null));
        assertNull(cache.getCachedFace(null, Direction.UP));
        assertNull(cache.getCachedFaceByStateId(-1, Direction.UP));
        assertNull(cache.getCachedAppearance(null));
        assertNull(cache.getCachedAppearanceByStateId(-1));
        assertEquals(ClientBlockAppearanceCache.UNTINTED_RGB, cache.resolveTintRgb(null, null, null, -1));
        assertEquals(ClientBlockAppearanceCache.UNTINTED_RGB, cache.resolveTintRgb(null, null, null, 0));

        // Resource-pack reload hooks cleanly bump generation
        long genBefore = cache.reloadGeneration();
        cache.clearCache();
        assertEquals(0, cache.cacheSize());
        assertEquals(genBefore + 1, cache.reloadGeneration());

        cache.onResourceManagerReload(null);
        assertEquals(genBefore + 2, cache.reloadGeneration());

        Object tokA = new Object();
        Object tokB = new Object();
        assertFalse(cache.invalidateIfTokenChanged(tokA));
        assertFalse(cache.invalidateIfTokenChanged(tokA));
        assertTrue(cache.invalidateIfTokenChanged(tokB));
        assertEquals(genBefore + 3, cache.reloadGeneration());
    }

    // -------------------------------------------------------------------------
    // Independent Reference Implementations (Zero Visual Degradation Check)
    // -------------------------------------------------------------------------

    private static int referenceApplyTintAndLight(
            int argb, int tintRgb, float shade, int blockLight, int skyLight, float skyDarken) {
        int a = (argb >>> 24) & 0xFF;
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;

        int maskedTint = tintRgb & 0x00FFFFFF;
        if (tintRgb != -1 && maskedTint != ClientBlockAppearanceCache.UNTINTED_RGB) {
            int tr = (maskedTint >>> 16) & 0xFF;
            int tg = (maskedTint >>> 8) & 0xFF;
            int tb = maskedTint & 0xFF;
            r = (r * tr + 127) / 255;
            g = (g * tg + 127) / 255;
            b = (b * tb + 127) / 255;
        }

        float clampedShade = Float.isFinite(shade) ? Math.max(0.0f, Math.min(2.0f, shade)) : 1.0f;
        int clampedBlock = Math.max(0, Math.min(15, blockLight));
        int clampedSky = Math.max(0, Math.min(15, skyLight));
        float darken;
        if (!Float.isFinite(skyDarken) || skyDarken <= 0.0f) {
            darken = 0.0f;
        } else if (skyDarken > 1.0f) {
            darken = Math.min(1.0f, skyDarken / 11.0f);
        } else {
            darken = skyDarken;
        }

        float blNorm = clampedBlock / 15.0f;
        float blockIntensity = blNorm * blNorm * 0.65f + blNorm * 0.35f;
        float slNorm = clampedSky / 15.0f;
        float skyScale = 1.0f - 0.65f * darken;
        float skyIntensity = (slNorm * slNorm * 0.60f + slNorm * 0.40f) * skyScale;

        float blockR = blockIntensity * 1.00f;
        float blockG = blockIntensity * 0.94f;
        float blockB = blockIntensity * 0.84f;

        float skyR = skyIntensity * (1.0f - 0.12f * darken);
        float skyG = skyIntensity * (1.0f - 0.05f * darken);
        float skyB = skyIntensity * (1.0f + 0.06f * darken);

        float lightR = Math.min(1.0f, Math.max(0.11f, refCombineLight(skyR, blockR)));
        float lightG = Math.min(1.0f, Math.max(0.11f, refCombineLight(skyG, blockG)));
        float lightB = Math.min(1.0f, Math.max(0.11f, refCombineLight(skyB, blockB)));

        int outR = Math.max(0, Math.min(255, Math.round(r * lightR * clampedShade)));
        int outG = Math.max(0, Math.min(255, Math.round(g * lightG * clampedShade)));
        int outB = Math.max(0, Math.min(255, Math.round(b * lightB * clampedShade)));
        return (a << 24) | (outR << 16) | (outG << 8) | outB;
    }

    private static float refCombineLight(float s, float b) {
        float cs = Math.max(0.0f, Math.min(1.0f, s));
        float cb = Math.max(0.0f, Math.min(1.0f, b));
        return 1.0f - (1.0f - cs) * (1.0f - cb);
    }

    private static int referenceAlphaBlendOver(int fgArgb, int bgArgb) {
        int fa = (fgArgb >>> 24) & 0xFF;
        if (fa == 0) return bgArgb;
        if (fa == 255) return fgArgb;
        int ba = (bgArgb >>> 24) & 0xFF;
        if (ba == 0) return fgArgb;
        float aF = fa / 255.0f;
        float aB = ba / 255.0f;
        float invAF = 1.0f - aF;
        float outA = aF + aB * invAF;
        if (outA <= 1e-6f) return 0;
        int fr = (fgArgb >>> 16) & 0xFF;
        int fg = (fgArgb >>> 8) & 0xFF;
        int fb = fgArgb & 0xFF;
        int br = (bgArgb >>> 16) & 0xFF;
        int bg = (bgArgb >>> 8) & 0xFF;
        int bb = bgArgb & 0xFF;
        float weightB = aB * invAF;
        int outR = Math.max(0, Math.min(255, Math.round((fr * aF + br * weightB) / outA)));
        int outG = Math.max(0, Math.min(255, Math.round((fg * aF + bg * weightB) / outA)));
        int outB = Math.max(0, Math.min(255, Math.round((fb * aF + bb * weightB) / outA)));
        int outAByte = Math.max(0, Math.min(255, Math.round(outA * 255.0f)));
        return (outAByte << 24) | (outR << 16) | (outG << 8) | outB;
    }

    private static int luma(int argb) {
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;
        return r * 30 + g * 59 + b * 11;
    }
}
