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
    void fingerprintInvalidatesOnSpriteChangeAndPrunesOldFile() throws Exception {
        AtlasStitchCache.Request req1 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, sampleSprites()
        );
        assertNotNull(req1);
        assertTrue(AtlasStitchCache.save(tempDir, req1, 256, 128, samplePlacements()));
        Path oldFile = tempDir.resolve(req1.fileName());
        assertTrue(Files.exists(oldFile));

        // Change one sprite dimension -> different fingerprint -> cache miss
        List<AtlasStitchCache.SpriteDim> updatedSprites = List.of(
                new AtlasStitchCache.SpriteDim("minecraft:block/stone", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:block/dirt", 16, 16),
                new AtlasStitchCache.SpriteDim("create:block/brass_casing", 32, 32),
                new AtlasStitchCache.SpriteDim("minecraft:missingno", 16, 16)
        );
        AtlasStitchCache.Request req2 = AtlasStitchCache.buildRequest(
                "minecraft:textures/atlas/blocks.png", 16384, 4, 0, 16, updatedSprites
        );
        assertNotNull(req2);
        assertNotEquals(req1.fileName(), req2.fileName());
        assertNull(AtlasStitchCache.tryLoad(tempDir, req2));

        // Saving updated layout prunes old stale file for the same atlas
        Map<String, AtlasStitchCache.Placement> updatedPlacements = new HashMap<>(samplePlacements());
        updatedPlacements.put("minecraft:block/stone", new AtlasStitchCache.Placement(0, 0, 32, 32));
        assertTrue(AtlasStitchCache.save(tempDir, req2, 256, 256, updatedPlacements));
        assertFalse(Files.exists(oldFile));
        assertTrue(Files.exists(tempDir.resolve(req2.fileName())));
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
