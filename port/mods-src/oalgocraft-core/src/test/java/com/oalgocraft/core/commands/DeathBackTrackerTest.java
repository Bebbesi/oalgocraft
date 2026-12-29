package com.oalgocraft.core.commands;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.commands.DeathBackTracker.DeathPoint;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

final class DeathBackTrackerTest {
    @AfterEach
    void tearDown() {
        DeathBackTracker.clearAll();
    }

    @Test
    void recordUseAndRearmOnNextDeath() {
        UUID id = UUID.randomUUID();
        BlockPos p1 = new BlockPos(100, 70, -250);
        DeathBackTracker.recordDeath(id, Level.NETHER, p1, 45.0f, 10.0f);

        Optional<DeathPoint> first = DeathBackTracker.resolveAvailable(id, Optional.empty(), 0.0f, 0.0f);
        assertTrue(first.isPresent());
        assertEquals(Level.NETHER, first.get().dimension());
        assertEquals(p1, first.get().pos());
        assertEquals(45.0f, first.get().yRot(), 0.001f);

        DeathBackTracker.markUsed(id, first.get());
        assertTrue(DeathBackTracker.resolveAvailable(id, Optional.of(GlobalPos.of(Level.NETHER, p1)), 0.0f, 0.0f).isEmpty());

        BlockPos p2 = new BlockPos(10, 80, 20);
        DeathBackTracker.recordDeath(id, Level.OVERWORLD, p2, 90.0f, -5.0f);
        Optional<DeathPoint> second = DeathBackTracker.resolveAvailable(id, Optional.empty(), 0.0f, 0.0f);
        assertTrue(second.isPresent());
        assertEquals(Level.OVERWORLD, second.get().dimension());
        assertEquals(p2, second.get().pos());
    }

    @Test
    void vanillaLastDeathFallbackWorksOnceAfterRestart() {
        UUID id = UUID.randomUUID();
        GlobalPos gp = GlobalPos.of(Level.END, new BlockPos(50, 64, 50));

        Optional<DeathPoint> first = DeathBackTracker.resolveAvailable(id, Optional.of(gp), 12.0f, 3.0f);
        assertTrue(first.isPresent());
        assertEquals(gp.dimension(), first.get().dimension());
        assertEquals(gp.pos(), first.get().pos());

        DeathBackTracker.markUsed(id, first.get());
        assertTrue(DeathBackTracker.resolveAvailable(id, Optional.of(gp), 12.0f, 3.0f).isEmpty());

        GlobalPos newer = GlobalPos.of(Level.END, new BlockPos(55, 64, 50));
        assertTrue(DeathBackTracker.resolveAvailable(id, Optional.of(newer), 12.0f, 3.0f).isPresent());
    }

    @Test
    void findSafeDestinationPrefersOriginAndAvoidsHazardsAndVoid() {
        BlockPos origin = new BlockPos(10, 70, 10);
        assertEquals(origin, DeathBackTracker.findSafeDestination(origin, -64, 319, p -> true, p -> false));

        // Origin blocked or hazarded -> moves up to y=71
        BlockPos blocked = origin;
        BlockPos found = DeathBackTracker.findSafeDestination(
                origin, -64, 319,
                p -> !p.equals(blocked),
                p -> p.equals(blocked));
        assertEquals(new BlockPos(10, 71, 10), found);

        // Lava at origin & above -> shifts laterally
        Set<BlockPos> hazards = Set.of(origin, origin.above(), origin.above(2));
        BlockPos lateral = DeathBackTracker.findSafeDestination(
                origin, -64, 319,
                p -> true,
                hazards::contains);
        assertTrue(!hazards.contains(lateral) && !hazards.contains(lateral.above()));

        // Void death clamps safely above minY
        BlockPos voidPos = new BlockPos(0, -80, 0);
        BlockPos clamped = DeathBackTracker.findSafeDestination(voidPos, -64, 319, p -> true, p -> false);
        assertEquals(-63, clamped.getY());
    }
}
