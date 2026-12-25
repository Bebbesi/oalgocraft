package com.oalgocraft.core.progression;

import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class AttunementSpawnSafetyTest {
    @Test
    void customAgeDimensionsAnchorAtOriginInsteadOfOverworldSpawn() {
        ResourceKey<Level> age16 = ResourceKey.create(
                Registries.DIMENSION,
                Identifier.fromNamespaceAndPath("oalgocraft", "age16")
        );
        BlockPos overworldSpawnInVoidRing = new BlockPos(240, 72, -192);

        assertEquals(BlockPos.ZERO, AttunementSpawnSafety.resolveOrigin(age16, overworldSpawnInVoidRing));
        assertEquals(overworldSpawnInVoidRing, AttunementSpawnSafety.resolveOrigin(Level.OVERWORLD, overworldSpawnInVoidRing));
        assertEquals(BlockPos.ZERO, AttunementSpawnSafety.resolveOrigin(Level.OVERWORLD, null));
    }

    @Test
    void spiralSearchPrefersOriginWhenSafeAndFindsNearbyIslandOverVoid() {
        Optional<BlockPos> direct = AttunementSpawnSafety.findSafeColumn((x, z) -> (x == 0 && z == 0) ? 65 : Integer.MIN_VALUE, 0, 0);
        assertEquals(Optional.of(new BlockPos(0, 65, 0)), direct);

        // Origin is void/ocean, nearest dry island is at (12, -8)
        List<BlockPos> visited = new ArrayList<>();
        Optional<BlockPos> nearby = AttunementSpawnSafety.findSafeColumn((x, z) -> {
            visited.add(new BlockPos(x, 0, z));
            return (x == 12 && z == -8) ? 142 : Integer.MIN_VALUE;
        }, 0, 0);
        assertEquals(Optional.of(new BlockPos(12, 142, -8)), nearby);
        assertTrue(visited.size() <= 100, "bounded spiral should inspect only a small neighborhood");
    }

    @Test
    void spiralSearchReturnsEmptyWhenEntireNeighborhoodIsVoidOrHazardous() {
        List<BlockPos> visited = new ArrayList<>();
        Optional<BlockPos> none = AttunementSpawnSafety.findSafeColumn((x, z) -> {
            visited.add(new BlockPos(x, 0, z));
            return Integer.MIN_VALUE;
        }, 0, 0);
        assertTrue(none.isEmpty());
        assertEquals(81, visited.size(), "16-block radius at 4-block step caps worst-case probes to 9x9=81 (3x3 chunks)");
    }

    @Test
    void fallbackPadHeightAdaptsToOceanVsVoidDimensionsAndClampsInsideBuildRange() {
        // Void floating-island dimension (age07/13/14/15/16: minY=0, maxY=256, seaLevel=-64 or 0)
        assertEquals(80, AttunementSpawnSafety.computeFallbackPadY(0, 256, -64));
        assertEquals(80, AttunementSpawnSafety.computeFallbackPadY(0, 256, 0));

        // Sea-level dimension (age09: minY=-64, maxY=320, seaLevel=24) -> dry pier just above water
        assertEquals(25, AttunementSpawnSafety.computeFallbackPadY(-64, 320, 24));
        assertEquals(64, AttunementSpawnSafety.computeFallbackPadY(-64, 320, 63));

        // Tight vertical range clamping
        assertEquals(120, AttunementSpawnSafety.computeFallbackPadY(0, 128, 200));
        assertEquals(16, AttunementSpawnSafety.computeFallbackPadY(0, 64, 5));
    }
}
