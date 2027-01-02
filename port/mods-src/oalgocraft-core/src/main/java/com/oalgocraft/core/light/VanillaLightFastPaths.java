package com.oalgocraft.core.light;

import it.unimi.dsi.fastutil.longs.LongSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.lighting.DataLayerStorageMap;

/**
 * Allocation-free fast paths for hot vanilla lighting operations in
 * {@code LayerLightSectionStorage} and {@code SkyLightSectionStorage}.
 */
public final class VanillaLightFastPaths {
    private VanillaLightFastPaths() {
    }

    /**
     * Exact allocation-free equivalent of
     * {@code SectionPos.aroundAndAtBlockPos(blockPos, affected::add)} for
     * {@code LayerLightSectionStorage.setStoredLevel(long, int)}.
     *
     * <p>Avoids both the capturing {@code invokedynamic LongConsumer} closure and redundant
     * {@code BlockPos} coordinate unpacking / {@code SectionPos.asLong} repacking on the ~67% of
     * blocks strictly interior to their 16x16x16 section ({@code relX/Y/Z in [1..14]}). On boundary
     * blocks ({@code 0} or {@code 15}), adds the exact same section keys in identical {@code x, y, z}
     * order as {@code SectionPos.aroundAndAtBlockPos}.
     */
    public static void markAffectedSections(
            int x,
            int y,
            int z,
            int relX,
            int relY,
            int relZ,
            long sectionPos,
            LongSet affected
    ) {
        if (relX != 0 && relX != 15 && relY != 0 && relY != 15 && relZ != 0 && relZ != 15) {
            affected.add(sectionPos);
            return;
        }
        int minX = (x - 1) >> 4;
        int maxX = (x + 1) >> 4;
        int minY = (y - 1) >> 4;
        int maxY = (y + 1) >> 4;
        int minZ = (z - 1) >> 4;
        int maxZ = (z + 1) >> 4;
        for (int sx = minX; sx <= maxX; sx++) {
            for (int sy = minY; sy <= maxY; sy++) {
                for (int sz = minZ; sz <= maxZ; sz++) {
                    affected.add(SectionPos.asLong(sx, sy, sz));
                }
            }
        }
    }

    /**
     * Exact tear-free equivalent of {@code SkyLightSectionStorage.getLightValue(long, false)}
     * reading exclusively from a single published {@code visibleSectionData} snapshot
     * ({@code cowMap}, {@code cowTop}, {@code currentLowestY}).
     */
    public static int getVisibleSkyLightValue(
            long blockPos,
            DataLayerStorageMap<?> visibleFallback,
            ShardedDataLayerMap cowMap,
            ShardedTopSectionsMap cowTop,
            int currentLowestY
    ) {
        long sectionPos = SectionPos.blockToSection(blockPos);
        int sectionY = SectionPos.y(sectionPos);
        int topY = cowTop.get(SectionPos.getZeroNode(sectionPos), currentLowestY);
        if (topY == currentLowestY || sectionY >= topY) {
            return 15;
        }
        DataLayer layer = cowMap != null ? cowMap.get(sectionPos) : visibleFallback.getLayer(sectionPos);
        if (layer == null) {
            blockPos = BlockPos.getFlatIndex(blockPos);
            while (layer == null) {
                sectionY++;
                if (sectionY >= topY) {
                    return 15;
                }
                sectionPos = SectionPos.offset(sectionPos, Direction.UP);
                layer = cowMap != null ? cowMap.get(sectionPos) : visibleFallback.getLayer(sectionPos);
            }
        }
        return layer.get(
                SectionPos.sectionRelative(BlockPos.getX(blockPos)),
                SectionPos.sectionRelative(BlockPos.getY(blockPos)),
                SectionPos.sectionRelative(BlockPos.getZ(blockPos))
        );
    }
}
