package com.oalgocraft.core.commands;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.core.commands.DeathBackData.DeathRecord;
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
        assertFalse(first.get().gravePlaced());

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
    void savedDataCodecRoundTripPersistsAndPreventsRestartRearm() {
        UUID playerId = UUID.randomUUID();
        UUID deathId = UUID.randomUUID();
        BlockPos rawDeath = new BlockPos(150, 100, 150);
        BlockPos gravePos = new BlockPos(150, 102, 151);

        DeathBackData original = new DeathBackData();
        DeathBackTracker.recordDeath(original, playerId, Level.OVERWORLD, rawDeath, 120.0f, 15.0f, 1_700_000_000_000L);
        DeathBackTracker.refineWithGravestone(original, playerId, deathId, Level.OVERWORLD, gravePos, 1_700_000_000_100L);

        // Simulate server restart before /back is consumed.
        JsonElement encoded = DeathBackData.CODEC.encodeStart(JsonOps.INSTANCE, original).getOrThrow();
        DeathBackData reloaded = DeathBackData.CODEC.parse(JsonOps.INSTANCE, encoded).getOrThrow();

        Optional<DeathPoint> afterRestart = DeathBackTracker.resolveAvailable(
                reloaded, playerId, Optional.of(GlobalPos.of(Level.OVERWORLD, rawDeath)), 0.0f, 0.0f);
        assertTrue(afterRestart.isPresent());
        assertEquals(gravePos, afterRestart.get().pos());
        assertEquals(120.0f, afterRestart.get().yRot(), 0.001f);
        assertTrue(afterRestart.get().gravePlaced());

        // Consume /back and simulate a second server restart.
        DeathBackTracker.markUsed(reloaded, playerId, afterRestart.get());
        JsonElement encodedUsed = DeathBackData.CODEC.encodeStart(JsonOps.INSTANCE, reloaded).getOrThrow();
        DeathBackData reloadedUsed = DeathBackData.CODEC.parse(JsonOps.INSTANCE, encodedUsed).getOrThrow();

        // Even though vanilla getLastDeathLocation() still points at rawDeath, /back MUST stay disabled.
        assertTrue(DeathBackTracker.resolveAvailable(
                reloadedUsed, playerId, Optional.of(GlobalPos.of(Level.OVERWORLD, rawDeath)), 0.0f, 0.0f).isEmpty());
        assertTrue(DeathBackTracker.resolveAvailable(
                reloadedUsed, playerId, Optional.of(GlobalPos.of(Level.OVERWORLD, gravePos)), 0.0f, 0.0f).isEmpty());

        // A genuinely new death location from vanilla fallback still works.
        BlockPos newerDeath = new BlockPos(200, 64, 200);
        assertTrue(DeathBackTracker.resolveAvailable(
                reloadedUsed, playerId, Optional.of(GlobalPos.of(Level.OVERWORLD, newerDeath)), 0.0f, 0.0f).isPresent());
    }

    @Test
    void gravestoneBreakClearsOnlyMatchingOwnerEntry() {
        UUID ownerId = UUID.randomUUID();
        UUID otherId = UUID.randomUUID();
        UUID oldDeathId = UUID.randomUUID();
        UUID latestDeathId = UUID.randomUUID();
        DeathBackData data = new DeathBackData();

        DeathBackTracker.recordDeath(data, ownerId, Level.OVERWORLD, new BlockPos(50, 70, 50), 0.0f, 0.0f, 100L);
        DeathBackTracker.refineWithGravestone(data, ownerId, latestDeathId, Level.OVERWORLD, new BlockPos(51, 70, 50), 101L);

        // Another player breaking the grave must NOT clear the owner's /back.
        assertFalse(DeathBackTracker.markGravestoneBroken(data, otherId, ownerId, latestDeathId));
        assertTrue(DeathBackTracker.resolveAvailable(data, ownerId, Optional.empty(), 0.0f, 0.0f).isPresent());

        // Owner breaking an older gravestone must NOT clear the latest /back.
        assertFalse(DeathBackTracker.markGravestoneBroken(data, ownerId, ownerId, oldDeathId));
        assertTrue(DeathBackTracker.resolveAvailable(data, ownerId, Optional.empty(), 0.0f, 0.0f).isPresent());

        // Owner breaking the matching gravestone consumes /back.
        assertTrue(DeathBackTracker.markGravestoneBroken(data, ownerId, ownerId, latestDeathId));
        assertTrue(DeathBackTracker.resolveAvailable(data, ownerId, Optional.empty(), 0.0f, 0.0f).isEmpty());
        Optional<DeathRecord> stored = data.get(ownerId);
        assertTrue(stored.isPresent() && stored.get().used());
    }

    @Test
    void vanillaLastDeathFallbackWorksOnceWhenNoSavedDataRecordExists() {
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
    void cooldownBlocksSpamForFiveSeconds() {
        UUID id = UUID.randomUUID();
        assertEquals(0, DeathBackTracker.remainingCooldownSeconds(id, 10_000L));

        DeathBackTracker.recordUseTime(id, 10_000L);
        assertEquals(5, DeathBackTracker.remainingCooldownSeconds(id, 10_000L));
        assertEquals(4, DeathBackTracker.remainingCooldownSeconds(id, 11_001L));
        assertEquals(1, DeathBackTracker.remainingCooldownSeconds(id, 14_999L));
        assertEquals(0, DeathBackTracker.remainingCooldownSeconds(id, 15_000L));
        assertEquals(0, DeathBackTracker.remainingCooldownSeconds(id, 25_000L));
    }

    @Test
    void findSafeDestinationPrefersSolidFloorAvoidsHazardsAndHandlesVoid() {
        BlockPos origin = new BlockPos(10, 70, 10);
        // Origin over open air, but (11, 70, 10) has a solid floor underneath -> picks (11, 70, 10).
        BlockPos solidSpot = new BlockPos(11, 70, 10);
        assertEquals(
                solidSpot,
                DeathBackTracker.findSafeDestination(
                        origin, -64, 319, false,
                        p -> true,
                        p -> false,
                        p -> p.equals(solidSpot.below())));

        // Origin blocked or hazarded -> moves up to y=71 on top of solid block at origin.
        BlockPos found = DeathBackTracker.findSafeDestination(
                origin, -64, 319, true,
                p -> !p.equals(origin),
                p -> p.equals(origin),
                p -> p.equals(origin));
        assertEquals(new BlockPos(10, 71, 10), found);

        // Lava at origin & above -> shifts laterally to solid safe ground.
        Set<BlockPos> hazards = Set.of(origin, origin.above(), origin.above(2));
        BlockPos lateral = DeathBackTracker.findSafeDestination(
                origin, -64, 319, false,
                p -> true,
                hazards::contains,
                p -> !hazards.contains(p));
        assertTrue(!hazards.contains(lateral) && !hazards.contains(lateral.above()));

        // No solid floor anywhere and gravePlaced -> safe fallback on top of gravestone.
        assertEquals(
                new BlockPos(10, 71, 10),
                DeathBackTracker.findSafeDestination(
                        origin, -64, 319, true,
                        p -> true,
                        p -> false,
                        p -> false));

        // Void death clamps safely above minY.
        BlockPos voidPos = new BlockPos(0, -80, 0);
        BlockPos clamped = DeathBackTracker.findSafeDestination(
                voidPos, -64, 319, false, p -> true, p -> false, p -> true);
        assertEquals(-63, clamped.getY());
    }
}
