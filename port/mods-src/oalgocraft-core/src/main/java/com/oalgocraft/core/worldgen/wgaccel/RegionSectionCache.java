package com.oalgocraft.core.worldgen.wgaccel;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.WorldGenRegion;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.Column;

import java.util.Optional;
import java.util.OptionalInt;
import java.util.function.Predicate;

/**
 * Direct chunk-section vertical column scanning for {@link Column#scan} on {@link WorldGenRegion}
 * (adapted from MIT-licensed Arona74/wgaccel).
 *
 * <p>Avoids per-block {@code WorldGenRegion.isStateAtPosition} chunk-map lookups and {@code BlockPos}
 * allocations along fixed {@code (x, z)} columns (dripstone clusters, basalt columns, root systems).
 *
 * <p>Kill-switch: {@code -Doalgocraft.wgaccel.column=false}
 */
public final class RegionSectionCache {
    private static final ThreadLocal<BlockPos.MutableBlockPos> MUTABLE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private RegionSectionCache() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.wgaccel.column", "true"));
    }

    public static Optional<Column> scanColumn(
            WorldGenRegion region,
            BlockPos origin,
            int range,
            Predicate<BlockState> insideTest,
            Predicate<BlockState> stopTest) {
        int px = origin.getX();
        int py = origin.getY();
        int pz = origin.getZ();
        int cx = px >> 4;
        int cz = pz >> 4;
        if (!region.hasChunk(cx, cz)) {
            return null;
        }

        ChunkAccess chunk = region.getChunk(cx, cz);
        int secCount = chunk.getSectionsCount();
        int sy0 = chunk.getSectionIndex(py);
        if (sy0 < 0 || sy0 >= secCount) {
            return null;
        }

        int lx = px & 15;
        int lz = pz & 15;
        LevelChunkSection sec0 = chunk.getSection(sy0);
        BlockState originState = sec0.getBlockState(lx, py & 15, lz);
        if (!insideTest.test(originState)) {
            return Optional.empty();
        }

        OptionalInt ceiling = scanDirection(region, chunk, secCount, originState, px, py, pz, lx, lz, sy0, sec0, range, 1, insideTest, stopTest);
        OptionalInt floor = scanDirection(region, chunk, secCount, originState, px, py, pz, lx, lz, sy0, sec0, range, -1, insideTest, stopTest);
        return Optional.of(Column.create(floor, ceiling));
    }

    private static OptionalInt scanDirection(
            WorldGenRegion region,
            ChunkAccess chunk,
            int secCount,
            BlockState originState,
            int px,
            int startY,
            int pz,
            int lx,
            int lz,
            int curSy,
            LevelChunkSection curSec,
            int range,
            int step,
            Predicate<BlockState> insideTest,
            Predicate<BlockState> stopTest) {
        int y = startY;
        boolean valid = true;
        BlockState state = originState;
        for (int i = 1; i < range; i++) {
            boolean inside = valid
                    ? insideTest.test(state)
                    : region.isStateAtPosition(MUTABLE_POS.get().set(px, y, pz), insideTest);
            if (!inside) {
                break;
            }
            y += step;
            int sy = chunk.getSectionIndex(y);
            if (sy != curSy) {
                curSy = sy;
                if (sy >= 0 && sy < secCount) {
                    curSec = chunk.getSection(sy);
                    valid = true;
                } else {
                    curSec = null;
                    valid = false;
                }
            }
            if (valid) {
                state = curSec.getBlockState(lx, y & 15, lz);
            }
        }

        boolean stop = valid
                ? stopTest.test(state)
                : region.isStateAtPosition(MUTABLE_POS.get().set(px, y, pz), stopTest);
        return stop ? OptionalInt.of(y) : OptionalInt.empty();
    }
}
