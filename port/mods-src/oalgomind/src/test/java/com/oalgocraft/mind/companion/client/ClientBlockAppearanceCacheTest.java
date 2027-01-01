package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.BoundedLruCache;
import com.oalgocraft.mind.companion.client.ClientBlockAppearanceCache.FaceTextureSample;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java unit tests for {@link ClientBlockAppearanceCache}:
 * tint + lighting + cardinal shading math, alpha blending, UV sampling, downsampling,
 * transparency classification, null-safety guards, and thread-safe bounded LRU eviction.
 */
class ClientBlockAppearanceCacheTest {

    // -------------------------------------------------------------------------
    // Tint & Lighting Math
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
    void cacheInstanceGuardsNullInputsAndClearCache() {
        ClientBlockAppearanceCache cache = new ClientBlockAppearanceCache(16);
        assertEquals(16, cache.maxEntries());
        assertEquals(0, cache.cacheSize());
        assertEquals(ClientBlockAppearanceCache.DEFAULT_MAX_ENTRIES, ClientBlockAppearanceCache.get().maxEntries());

        // Null state / level / tintIndex < 0 must never throw
        FaceTextureSample nullSample = cache.sampleBlockFace(null, null, null, null);
        assertNotNull(nullSample);
        assertEquals(1, nullSample.width());
        assertEquals(ClientBlockAppearanceCache.UNTINTED_RGB, cache.resolveTintRgb(null, null, null, -1));
        assertEquals(ClientBlockAppearanceCache.UNTINTED_RGB, cache.resolveTintRgb(null, null, null, 0));

        cache.clearCache();
        assertEquals(0, cache.cacheSize());
    }

    private static int luma(int argb) {
        int r = (argb >>> 16) & 0xFF;
        int g = (argb >>> 8) & 0xFF;
        int b = argb & 0xFF;
        return r * 30 + g * 59 + b * 11;
    }
}
