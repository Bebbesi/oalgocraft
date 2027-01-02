package com.oalgocraft.core.cache.atlas;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class AtlasStitchCacheTest {

    @TempDir
    Path tempDir;

    @AfterEach
    void clearSystemProperty() {
        System.clearProperty(AtlasStitchCache.DISABLE_PROPERTY);
    }

    private static List<AtlasStitchCache.SpriteDim> sampleSprites() {
        return List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 16, 16),
                new AtlasStitchCache.SpriteDim("minecraft:block/dirt", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
    }

    private static Map<String, AtlasStitchCache.Placement> samplePlacements() {
        Map<String, AtlasStitchCache.Placement> map = new HashMap<>();
        map.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 16, 16));
        map.put("minecraft:block/dirt", new AtlasStitchCache.Placement(32, 0, 16, 16));
        map.put("create:block/brass_casing", new AtlasStitchCache.Placement(64, 0, 32, 32));
        map.put("minecraft:missingno", new AtlasStitchCache.Placement(0, 32, 16, 16));
        return map;
    }

    @Test
    void missThenSaveThenHitReturnsExactPlacements() {
        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sampleSprites()
        );
        assertNotNull(req);
        assertNull(AtlasStitchCache.tryLoad(tempDir, req));

        assertTrue(AtlasStitchCache.save(tempDir, req, 256, 128, samplePlacements()));

        // Independent request with reversed sprite order must produce identical fingerprint and hit
        List<AtlasStitchCache.SpriteDim> reversed = sampleSprites().reversed();
        AtlasStitchCache.Request req2 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, reversed
        );
        assertNotNull(req2);
        assertEquals(req.fileName(), req2.fileName());

        AtlasStitchCache.CachedLayout loaded = AtlasStitchCache.tryLoad(tempDir, req2);
        assertNotNull(loaded);
        assertEquals(256, loaded.atlasWidth());
        assertEquals(128, loaded.atlasHeight());
        assertEquals(4, loaded.mipLevel());
        assertEquals(16, loaded.padding());
        assertEquals(samplePlacements(), loaded.placements());
    }

    @Test
    void fingerprintInvalidatesOnSpriteChangeAndRetainsThreeSlotLru() throws Exception {
        AtlasStitchCache.Request req1 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sampleSprites()
        );
        assertNotNull(req1);
        assertTrue(AtlasStitchCache.save(tempDir, req1, 256, 128, samplePlacements()));
        Path f1 = tempDir.resolve(req1.fileName());
        assertTrue(Files.exists(f1));

        // Slot 2: change one sprite dimension -> different fingerprint -> cache miss, req1 retained in 3-slot LRU
        List<AtlasStitchCache.SpriteDim> sprites2 = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:block/dirt", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        AtlasStitchCache.Request req2 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sprites2
        );
        assertNotNull(req2);
        assertNotEquals(req1.fileName(), req2.fileName());
        assertNull(AtlasStitchCache.tryLoad(tempDir, req2));

        Map<String, AtlasStitchCache.Placement> placements2 = new HashMap<>(samplePlacements());
        placements2.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 32, 32));
        assertTrue(AtlasStitchCache.save(tempDir, req2, 256, 256, placements2));
        Path f2 = tempDir.resolve(req2.fileName());
        assertTrue(Files.exists(f1), "3-slot LRU must retain previous layout on toggle");
        assertTrue(Files.exists(f2));

        // Slot 3
        List<AtlasStitchCache.SpriteDim> sprites3 = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 64, 64),
                new AtlasStitchCache.SpriteDim("minecraft:block/dirt", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        AtlasStitchCache.Request req3 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sprites3
        );
        assertNotNull(req3);
        Map<String, AtlasStitchCache.Placement> placements3 = new HashMap<>(samplePlacements());
        placements3.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 64, 64));
        assertTrue(AtlasStitchCache.save(tempDir, req3, 256, 256, placements3));
        Path f3 = tempDir.resolve(req3.fileName());

        // Stagger mtimes cleanly so LRU order is deterministic: f2 (oldest) < f3 < f1 (touched on toggle-back HIT)
        long base = System.currentTimeMillis() - 60_000L;
        Files.setLastModifiedTime(f1, java.nio.file.attribute.FileTime.fromMillis(base));
        Files.setLastModifiedTime(f2, java.nio.file.attribute.FileTime.fromMillis(base + 1_000L));
        Files.setLastModifiedTime(f3, java.nio.file.attribute.FileTime.fromMillis(base + 5_000L));

        // Toggle back to req1 -> instant HIT and refreshes f1's LRU timestamp above f2 & f3!
        assertNotNull(AtlasStitchCache.tryLoadFast(tempDir, req1), "toggling back to slot 1 must HIT");

        // Slot 4 -> must evict f2 (least recently used), keeping exact 3 slots {f1, f3, f4}!
        List<AtlasStitchCache.SpriteDim> sprites4 = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 128, 128),
                new AtlasStitchCache.SpriteDim("minecraft:block/dirt", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        AtlasStitchCache.Request req4 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sprites4
        );
        assertNotNull(req4);
        Map<String, AtlasStitchCache.Placement> placements4 = new HashMap<>(samplePlacements());
        placements4.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 128, 128));
        assertTrue(AtlasStitchCache.save(tempDir, req4, 256, 256, placements4));
        Path f4 = tempDir.resolve(req4.fileName());

        assertTrue(Files.exists(f1), "recently hit slot 1 must be retained");
        assertFalse(Files.exists(f2), "least-recently-used slot 2 must be evicted on 4th layout");
        assertTrue(Files.exists(f3), "slot 3 must be retained");
        assertTrue(Files.exists(f4), "newly saved slot 4 must be retained");
    }

    @Test
    void lockstepFastLoadReconstructsExactCoordinatesIncludingNonAsciiIds() {
        List<AtlasStitchCache.SpriteDim> unsorted = List.of(
                new AtlasStitchCache.SpriteDim("mod:item/café_cup", 16, 16),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32)
        );
        Map<String, AtlasStitchCache.Placement> placements = Map.of(
                "mod:item/café_cup", new AtlasStitchCache.Placement(0, 0, 16, 16),
                "minecraft:missingno", new AtlasStitchCache.Placement(16, 0, 16, 16),
                "create:block/brass_casing", new AtlasStitchCache.Placement(32, 0, 32, 32)
        );

        AtlasStitchCache.IndexedRequest indexed = AtlasStitchCache.buildIndexedRequest(
                "minecraft:textures/atlas/items.png", 32768, 0, 0, 0, unsorted
        );
        assertNotNull(indexed);
        assertTrue(AtlasStitchCache.save(tempDir, indexed.request(), 128, 64, 0, 0, placements));

        AtlasStitchCache.FastCachedLayout fast = AtlasStitchCache.tryLoadFast(tempDir, indexed.request());
        assertNotNull(fast);
        assertEquals(128, fast.atlasWidth());
        assertEquals(64, fast.atlasHeight());
        assertEquals(unsorted.size(), fast.xs().length);

        int[] perm = indexed.sortedToOriginalIndex();
        for (int i = 0; i < perm.length; i++) {
            AtlasStitchCache.SpriteDim orig = unsorted.get(perm[i]);
            AtlasStitchCache.Placement exp = placements.get(orig.id());
            assertEquals(exp.x(), fast.xs()[i]);
            assertEquals(exp.y(), fast.ys()[i]);
        }
    }

    @Test
    void corruptOrTruncatedFileFallsBackAndDeletesSilently() throws Exception {
        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sampleSprites()
        );
        assertNotNull(req);
        assertTrue(AtlasStitchCache.save(tempDir, req, 256, 128, samplePlacements()));
        Path cacheFile = tempDir.resolve(req.fileName());

        // Flip a byte in the payload -> CRC32 mismatch -> null + deleted
        byte[] bytes = Files.readAllBytes(cacheFile);
        bytes[12] ^= 0x5A;
        Files.write(cacheFile, bytes);

        assertNull(AtlasStitchCache.tryLoad(tempDir, req));
        assertFalse(Files.exists(cacheFile));

        // Truncated file -> null + deleted
        Files.write(cacheFile, new byte[]{1, 2, 3, 4});
        assertNull(AtlasStitchCache.tryLoad(tempDir, req));
        assertFalse(Files.exists(cacheFile));
    }

    @Test
    void killSwitchDisablesLoadAndSave() {
        System.setProperty(AtlasStitchCache.DISABLE_PROPERTY, "false");
        assertFalse(AtlasStitchCache.isEnabled());

        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sampleSprites()
        );
        assertNotNull(req);
        assertFalse(AtlasStitchCache.save(tempDir, req, 256, 128, samplePlacements()));
        assertNull(AtlasStitchCache.tryLoad(tempDir, req));
    }

    @Test
    void duplicateSpriteIdsReturnNullRequest() {
        List<AtlasStitchCache.SpriteDim> dupes = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 16, 16),
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 16, 16)
        );
        assertNull(AtlasStitchCache.buildRequest("minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, dupes));
    }

    @Test
    void largeAtlas50kSpritesShuffledOrderRoundTripsAndHits() {
        int count = 50_000;
        java.util.List<AtlasStitchCache.SpriteDim> dims = new java.util.ArrayList<>(count);
        Map<String, AtlasStitchCache.Placement> placements = new HashMap<>(count * 2);
        for (int i = 0; i < count; i++) {
            String id = "mod" + (i % 50) + ":block/sprite_" + i;
            dims.add(new AtlasStitchCache.SpriteDim(id, 16, 16));
            int x = (i % 512) * 16;
            int y = (i / 512) * 16;
            placements.put(id, new AtlasStitchCache.Placement(x, y, 16, 16));
        }
        AtlasStitchCache.Request req1 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 0, 0, 0, dims
        );
        assertNotNull(req1);
        assertTrue(AtlasStitchCache.save(tempDir, req1, 8192, 8192, placements));

        // Shuffle sprite order to simulate parallel Worker-Main nondeterminism
        java.util.List<AtlasStitchCache.SpriteDim> shuffled = new java.util.ArrayList<>(dims);
        java.util.Collections.shuffle(shuffled, new java.util.Random(42L));
        AtlasStitchCache.Request req2 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 0, 0, 0, shuffled
        );
        assertNotNull(req2);
        assertEquals(req1.fileName(), req2.fileName());

        AtlasStitchCache.CachedLayout loaded = AtlasStitchCache.tryLoad(tempDir, req2);
        assertNotNull(loaded);
        assertEquals(count, loaded.placements().size());
        assertEquals(placements.get("mod0:block/sprite_0"), loaded.placements().get("mod0:block/sprite_0"));
        assertEquals(placements.get("mod49:block/sprite_49999"), loaded.placements().get("mod49:block/sprite_49999"));
    }

    @Test
    void clampedMipLevelForSmall4x4SpriteRoundTripsCleanly() {
        List<AtlasStitchCache.SpriteDim> spritesWith4x4 = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 16, 16),
                new AtlasStitchCache.SpriteDim("mod:block/tiny_4x4", 4, 4),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        assertEquals(2, AtlasStitchCache.computeClampedMipLevel(4, spritesWith4x4));

        Map<String, AtlasStitchCache.Placement> placements = new HashMap<>();
        placements.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 16, 16));
        placements.put("mod:block/tiny_4x4", new AtlasStitchCache.Placement(32, 0, 4, 4));
        placements.put("minecraft:missingno", new AtlasStitchCache.Placement(48, 0, 16, 16));

        // Even if the request was built with unclamped maxMipLevel=4, save() + tryLoad() must
        // store and restore the clamped post-stitch mipLevel=2 and padding=4 so 4 >> mip >= 1.
        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, spritesWith4x4
        );
        assertNotNull(req);
        assertTrue(AtlasStitchCache.save(tempDir, req, 128, 64, 2, 4, placements));

        AtlasStitchCache.CachedLayout loaded = AtlasStitchCache.tryLoad(tempDir, req);
        assertNotNull(loaded);
        assertEquals(2, loaded.mipLevel());
        assertEquals(4, loaded.padding());
        assertTrue((4 >> loaded.mipLevel()) >= 1);
    }

    @Test
    void safeMipLevelPreventsZeroDimensionNativeImageForTinySprites() {
        assertEquals(0, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(1, 1, 2));
        assertEquals(0, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(1, 16, 2));
        assertEquals(1, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(2, 2, 2));
        assertEquals(1, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(2, 16, 2));
        assertEquals(2, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(4, 4, 2));
        assertEquals(2, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(16, 16, 2));
        assertEquals(4, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForDimensions(16, 16, 4));
    }

    @Test
    void zeroPaddingTightEdgeAtlasRoundTripsCleanly() {
        List<AtlasStitchCache.SpriteDim> guiSprites = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:tooltip/background", 16, 16),
                new AtlasStitchCache.SpriteDim("minecraft:tooltip/frame", 16, 16),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        // Tightly packed with padding = 0 right up to the atlas right/bottom edges (x + w == 32, y + h == 32)
        Map<String, AtlasStitchCache.Placement> tightPlacements = new HashMap<>();
        tightPlacements.put("minecraft:tooltip/background", new AtlasStitchCache.Placement(0, 0, 16, 16));
        tightPlacements.put("minecraft:tooltip/frame", new AtlasStitchCache.Placement(16, 0, 16, 16));
        tightPlacements.put("minecraft:missingno", new AtlasStitchCache.Placement(16, 16, 16, 16));

        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/gui.png", 16384, 0, 0, 0, guiSprites
        );
        assertNotNull(req);
        assertTrue(AtlasStitchCache.save(tempDir, req, 32, 32, 0, 0, tightPlacements));

        AtlasStitchCache.CachedLayout loaded = AtlasStitchCache.tryLoad(tempDir, req);
        assertNotNull(loaded);
        assertEquals(0, loaded.mipLevel());
        assertEquals(0, loaded.padding());
        assertEquals(tightPlacements, loaded.placements());
    }

    @Test
    void mismatchedPaddingExceedingAtlasBoundsIsRejected() {
        List<AtlasStitchCache.SpriteDim> particleSprites = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:particle/bubble", 8, 8),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 8, 8)
        );
        // Packed tightly for padding = 0 on a 16x8 atlas (x + w == 16, y + h == 8)
        Map<String, AtlasStitchCache.Placement> tightPlacements = new HashMap<>();
        tightPlacements.put("minecraft:particle/bubble", new AtlasStitchCache.Placement(0, 0, 8, 8));
        tightPlacements.put("minecraft:missingno", new AtlasStitchCache.Placement(8, 0, 8, 8));

        AtlasStitchCache.Request req = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/particles.png", 16384, 0, 0, 1, particleSprites
        );
        assertNotNull(req);
        // Persisting with mismatched padding = 1 on an edge-aligned padding = 0 atlas must be
        // rejected by tryLoad (x + w + padding * 2 > atlasWidth) and auto-deleted.
        assertTrue(AtlasStitchCache.save(tempDir, req, 16, 8, 0, 1, tightPlacements));
        Path cacheFile = tempDir.resolve(req.fileName());
        assertTrue(Files.exists(cacheFile));

        assertNull(AtlasStitchCache.tryLoad(tempDir, req));
        assertFalse(Files.exists(cacheFile));
    }

    @Test
    void safeMipLevelClampsAgainstBackingOriginalImageDimensions() {
        // Simulates Fusion DummyTextureSpriteContents$Child: FrameSize(16, 16) backed by 1x1 EMPTY_IMAGE
        assertEquals(0, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForSpriteDimensions(16, 16, 1, 1, 2));
        assertEquals(0, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForSpriteDimensions(16, 16, 1, 16, 2));
        assertEquals(1, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForSpriteDimensions(16, 16, 2, 2, 2));
        assertEquals(2, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForSpriteDimensions(16, 16, 16, 16, 2));
        assertEquals(2, com.oalgocraft.core.client.ParallelMipmapRunner.safeMipLevelForSpriteDimensions(4, 4, 16, 16, 4));
    }
}
