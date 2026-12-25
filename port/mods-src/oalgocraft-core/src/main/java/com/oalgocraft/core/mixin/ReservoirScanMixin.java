package com.oalgocraft.core.mixin;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Set;
import net.minecraft.server.level.ColumnPos;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Immersive Petroleum finds the shape of an oil field with a method that calls itself for every block, over a thousand
 * calls deep. World generation can run out of stack there, and Windows then closes the game without a crash report. A
 * queue visits the same blocks.
 */
@Pseudo
@Mixin(targets = "flaxbeard.immersivepetroleum.api.reservoir.ReservoirPolygon", remap = false)
abstract class ReservoirScanMixin {
    @Unique
    private static final String SCAN = "Lflaxbeard/immersivepetroleum/api/reservoir/ReservoirPolygon;"
            + "scan(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;Ljava/util/Set;)V";

    @Unique
    private Deque<ColumnPos> oalgocraft$toVisit;

    @Shadow(remap = false)
    abstract void scan(Level level, ColumnPos pos, Set<?> found);

    @Redirect(method = "<init>(Lnet/minecraft/world/level/Level;Lnet/minecraft/server/level/ColumnPos;)V",
            at = @At(value = "INVOKE", target = SCAN))
    private void oalgocraft$visitAll(@Coerce Object self, Level level, ColumnPos start, Set<?> found) {
        this.oalgocraft$toVisit = new ArrayDeque<>();
        for (ColumnPos pos = start; pos != null; pos = this.oalgocraft$toVisit.pollLast()) this.scan(level, pos, found);
        this.oalgocraft$toVisit = null;
    }

    @Redirect(method = "scan", at = @At(value = "INVOKE", target = SCAN))
    private void oalgocraft$visitLater(@Coerce Object self, Level level, ColumnPos pos, Set<?> found) {
        this.oalgocraft$toVisit.add(pos);
    }
}
