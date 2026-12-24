package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.core.worldgen.wgaccel.DiskColumns;
import net.minecraft.core.BlockPos;
import net.minecraft.util.RandomSource;
import net.minecraft.util.valueproviders.IntProvider;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.blockpredicates.BlockPredicate;
import net.minecraft.world.level.levelgen.feature.DiskFeature;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(DiskFeature.class)
public abstract class DiskFeatureMixin {
    @Shadow
    @Final
    private BlockPredicate target;

    @Shadow
    @Final
    private IntProvider radius;

    @Shadow
    @Final
    private int halfHeight;

    @Shadow
    protected abstract boolean placeColumn(WorldGenLevel level, RandomSource random, int top, int bottom, BlockPos.MutableBlockPos pos);

    @WrapMethod(method = "place", require = 0)
    private boolean oalgo$fastPlace(
            WorldGenLevel level,
            ChunkGenerator chunkGenerator,
            RandomSource random,
            BlockPos origin,
            Operation<Boolean> original) {
        if (!DiskColumns.isEnabled()) {
            return original.call(level, chunkGenerator, random, origin);
        }

        int ox = origin.getX();
        int oy = origin.getY();
        int oz = origin.getZ();
        int top = oy + this.halfHeight;
        int bottom = oy - this.halfHeight - 1;
        int r = this.radius.sample(random);

        int mode = DiskColumns.beginDisk(this.target, level, ox, oz, r, top, bottom);
        if (mode == DiskColumns.DISK_EMPTY) {
            return false;
        }

        boolean placedAny = false;
        try {
            BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
            int r2 = r * r;
            // Exact same z-outer, x-inner order as BlockPos.betweenClosed
            for (int dz = -r; dz <= r; dz++) {
                int dz2 = dz * dz;
                int pz = oz + dz;
                for (int dx = -r; dx <= r; dx++) {
                    if (dx * dx + dz2 <= r2) {
                        mpos.set(ox + dx, oy, pz);
                        if (!DiskColumns.skipDiskColumn(level, top, bottom, mpos)) {
                            try {
                                placedAny |= this.placeColumn(level, random, top, bottom, mpos);
                            } finally {
                                DiskColumns.doneColumn();
                            }
                        }
                    }
                }
            }
            return placedAny;
        } finally {
            DiskColumns.endDisk();
        }
    }

    @Redirect(
            method = "placeColumn",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/levelgen/blockpredicates/BlockPredicate;test(Ljava/lang/Object;Ljava/lang/Object;)Z"
            ),
            require = 0
    )
    private boolean oalgo$fastColumnTest(BlockPredicate predicate, Object level, Object pos) {
        if (!DiskColumns.isEnabled()) {
            return predicate.test((WorldGenLevel) level, (BlockPos) pos);
        }
        return DiskColumns.test(predicate, (WorldGenLevel) level, (BlockPos) pos);
    }
}
