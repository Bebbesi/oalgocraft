package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.wgaccel.RegionSectionCache;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.WorldGenRegion;
import net.minecraft.world.level.LevelSimulatedReader;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Column;
import org.spongepowered.asm.mixin.Mixin;

import java.util.Optional;
import java.util.function.Predicate;

@Mixin(Column.class)
public abstract class ColumnScanMixin {
    @WrapMethod(method = "scan", require = 0)
    private static Optional<Column> oalgo$fastScan(
            LevelSimulatedReader level,
            BlockPos pos,
            int range,
            Predicate<BlockState> insideTest,
            Predicate<BlockState> stopTest,
            Operation<Optional<Column>> original) {
        if (level instanceof WorldGenRegion region && RegionSectionCache.isEnabled()) {
            Optional<Column> fast = RegionSectionCache.scanColumn(region, pos, range, insideTest, stopTest);
            if (fast != null) {
                return fast;
            }
        }
        return original.call(level, pos, range, insideTest, stopTest);
    }
}
