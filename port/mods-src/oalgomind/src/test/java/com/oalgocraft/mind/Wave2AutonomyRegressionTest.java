package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.AudioEvent;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MovementGoal;
import com.oalgocraft.mind.autonomy.CombatWeaponController;
import com.oalgocraft.mind.autonomy.CraftingEngine;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftPlan;
import com.oalgocraft.mind.autonomy.CraftingEngine.CraftStep;
import com.oalgocraft.mind.autonomy.CraftingEngine.Recipe;
import com.oalgocraft.mind.autonomy.NavigationTask;
import com.oalgocraft.mind.autonomy.PathNode;
import com.oalgocraft.mind.autonomy.PathNode.Action;
import com.oalgocraft.mind.autonomy.PathNode.BlockPos3;
import com.oalgocraft.mind.autonomy.Pathfinder3D;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanOptions;
import com.oalgocraft.mind.autonomy.Pathfinder3D.PlanResult;
import com.oalgocraft.mind.autonomy.Pathfinder3D.VoxelWorldView;
import com.oalgocraft.mind.autonomy.SafeMinerTask;
import com.oalgocraft.mind.autonomy.SafeMinerTask.BlockClassifier;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReason;
import com.oalgocraft.mind.autonomy.SafeMinerTask.HazardReport;
import com.oalgocraft.mind.autonomy.SurvivalReflexEngine;
import com.oalgocraft.mind.motor.BlockInteractionEngine;
import com.oalgocraft.mind.perception.AudioSenseEngine;
import com.oalgocraft.mind.perception.OalgoMindLogAppender;
import com.oalgocraft.mind.perception.OalgoMindLogNoiseFilter;
import com.oalgocraft.mind.perception.PlayerTelemetryCollector;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Wave-2 regression tests covering Thread B (t-w2-autonomy) fixes across log noise tagging &
 * burst deduplication, audio capture, strict Pathfinder3D hazard avoidance, SafeMinerTask safety &
 * tool-swap diagnostics, SurvivalReflexEngine slot mapping & auto-eat, CraftingEngine UI planning
 * & container safety helpers, NavigationTask voxel-vs-continuous arrival & replanning,
 * PlayerTelemetryCollector coordinate formatting, and BlockInteractionEngine GUI opening helpers.
 */
class Wave2AutonomyRegressionTest {
    private static final double EPS = 1e-4;

    @BeforeEach
    void setUp() {
        MindContext.get().resetForTests();
    }

    @AfterEach
    void tearDown() {
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // Synthetic voxel world for Pathfinder3D regressions
    // -------------------------------------------------------------------------

    private static final class SyntheticWorld implements VoxelWorldView {
        private final int minX, maxX, minY, maxY, minZ, maxZ;
        private final Set<BlockPos3> solid = new HashSet<>();
        private final Set<BlockPos3> lava = new HashSet<>();
        private final Set<BlockPos3> fire = new HashSet<>();
        private final Set<BlockPos3> water = new HashSet<>();
        private final Set<BlockPos3> magma = new HashSet<>();
        private final Set<BlockPos3> cactus = new HashSet<>();
        private final Set<BlockPos3> powderSnow = new HashSet<>();
        private final Set<BlockPos3> unbreakable = new HashSet<>();

        SyntheticWorld(int minX, int maxX, int minY, int maxY, int minZ, int maxZ) {
            this.minX = minX;
            this.maxX = maxX;
            this.minY = minY;
            this.maxY = maxY;
            this.minZ = minZ;
            this.maxZ = maxZ;
        }

        SyntheticWorld fillFloor(int y) {
            for (int x = minX; x <= maxX; x++) {
                for (int z = minZ; z <= maxZ; z++) {
                    solid.add(new BlockPos3(x, y, z));
                }
            }
            return this;
        }

        SyntheticWorld setSolid(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            clear(x, y, z);
            solid.add(p);
            return this;
        }

        SyntheticWorld clear(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            solid.remove(p);
            lava.remove(p);
            fire.remove(p);
            water.remove(p);
            magma.remove(p);
            cactus.remove(p);
            powderSnow.remove(p);
            unbreakable.remove(p);
            return this;
        }

        SyntheticWorld setLava(int x, int y, int z) {
            clear(x, y, z);
            lava.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld setFire(int x, int y, int z) {
            clear(x, y, z);
            fire.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld setWater(int x, int y, int z) {
            clear(x, y, z);
            water.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld setMagma(int x, int y, int z) {
            clear(x, y, z);
            solid.add(new BlockPos3(x, y, z));
            magma.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld setCactus(int x, int y, int z) {
            clear(x, y, z);
            solid.add(new BlockPos3(x, y, z));
            cactus.add(new BlockPos3(x, y, z));
            return this;
        }

        SyntheticWorld setPowderSnow(int x, int y, int z) {
            clear(x, y, z);
            powderSnow.add(new BlockPos3(x, y, z));
            return this;
        }

        @Override
        public boolean isLoaded(int x, int y, int z) {
            return x >= minX && x <= maxX && y >= minY && y <= maxY && z >= minZ && z <= maxZ;
        }

        @Override
        public boolean isSolid(int x, int y, int z) {
            return solid.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isPassable(int x, int y, int z) {
            BlockPos3 p = new BlockPos3(x, y, z);
            return !solid.contains(p) || cactus.contains(p);
        }

        @Override
        public boolean isLava(int x, int y, int z) {
            return lava.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isFire(int x, int y, int z) {
            return fire.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isWater(int x, int y, int z) {
            return water.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isMagma(int x, int y, int z) {
            return magma.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isCactus(int x, int y, int z) {
            return cactus.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isPowderSnow(int x, int y, int z) {
            return powderSnow.contains(new BlockPos3(x, y, z));
        }

        @Override
        public boolean isUnbreakable(int x, int y, int z) {
            return unbreakable.contains(new BlockPos3(x, y, z));
        }

        @Override
        public int getMinY() {
            return minY;
        }

        @Override
        public int getMaxY() {
            return maxY;
        }
    }

    // -------------------------------------------------------------------------
    // 1. OalgoMindLogNoiseFilter & OalgoMindLogAppender
    // -------------------------------------------------------------------------

    @Test
    void logNoiseFilterTagsOfflineAuthAndProtectsRealBugs() {
        assertEquals(6, OalgoMindLogNoiseFilter.ruleCount());
        assertEquals(6, OalgoMindLogNoiseFilter.rules().size());

        // All 6 offline_auth rules (positive matches)
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "Download-1", "ERROR", "Failed to fetch user properties",
                        "com.mojang.authlib.exceptions.InvalidCredentialsException: Status: 401"));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "com.mojang.realmsclient.client.RealmsClient", "WARN",
                        "Failed to fetch Realms feature flags",
                        "Failed to parse into SignedJWT: 0"));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "com.mojang.realmsclient.RealmsAvailability", "WARN",
                        "Couldn't connect to realms",
                        "Realms authentication error: Failed to parse into SignedJWT: 0"));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "com.mojang.realmsclient.client.RealmsClient", "INFO",
                        "Could not authorize you against Realms server: Failed to parse into SignedJWT: 0",
                        null));
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                OalgoMindLogNoiseFilter.classifyNoise(
                        "com.mojang.authlib.services.signaling.MinecraftServicesSignalingService", "WARN",
                        "Signaling authentication rejected",
                        "HTTP status=401"));
        assertTrue(OalgoMindLogNoiseFilter.isKnownOfflineNoise(
                "com.mojang.authlib.yggdrasil.YggdrasilUserApiService", "ERROR",
                "InvalidCredentialsException: Status: 401", null));

        // Negative safety guarantees: real bugs, FATAL, and OalgoMind/OalgoCraft loggers stay untagged
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "Download-1", "ERROR", "Failed to fetch user properties",
                "java.lang.NullPointerException: boom"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "Download-1", "ERROR", "Failed to fetch user properties: NullPointerException", null));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "com.mojang.realmsclient.client.RealmsClient", "ERROR",
                "Couldn't connect to realms",
                "java.net.SocketTimeoutException: HTTP 500"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "Download-1", "FATAL", "Failed to fetch user properties",
                "InvalidCredentialsException: Status: 401"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "com.oalgocraft.mind.bridge.HttpApiServer", "ERROR",
                "Failed to fetch user properties",
                "InvalidCredentialsException: Status: 401"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "oalgomind.nav", "WARN", "Couldn't connect to realms", "SignedJWT: 0"));
        assertNull(OalgoMindLogNoiseFilter.classifyNoise(
                "mezz.jei.library.load", "ERROR", "Unknown ingredient type: ChemicalStack", null));
    }

    @Test
    void logAppenderBurstDedupeOfflineTaggingAndRawFallback() {
        List<String> published = new ArrayList<>();
        MindContext.get().setEventSink((topic, severity, data) -> published.add(topic + ":" + severity));

        OalgoMindLogAppender appender = new OalgoMindLogAppender(5000, false, 5000L);
        appender.register();

        // Simulate 3,664 JEI ChemicalStack error spam with varying thread IDs/coords/digits
        for (int i = 0; i < 3664; i++) {
            String msg = "Found a broken recipe on Thread[#" + (600 + (i % 5))
                    + ",JEI-AsyncStart] at (" + i + ", -60, -232): Unknown ingredient type ChemicalStack";
            appender.record("ERROR", "mezz.jei.library.load", "JEI-AsyncStart", msg, null);
        }

        // Offline auth noise entry flushes JEI burst summary immediately because it is a new signature
        appender.record("ERROR", "net.minecraft.client.Minecraft", "Download-1",
                "Failed to fetch user properties",
                new RuntimeException("InvalidCredentialsException: Status: 401"));

        // Distinct INFO entries preserve digits so they do not collapse
        for (int i = 0; i < 3; i++) {
            appender.record("INFO", "mod.info", "Render thread", "entry-" + i, null);
        }

        assertEquals(3668L, appender.getTotalCaptured());
        assertEquals(3663L, appender.getTotalSuppressed());
        assertEquals(1L, appender.getNoiseTotal());

        // Deduplicated view without noise: JEI first + JEI [x3663 suppressed] + 3 INFO = 5
        JsonObject noNoise = appender.queryRecent(0L, 50, null, false, null, null, false, true);
        assertEquals(5, noNoise.get("count").getAsInt());
        assertFalse(noNoise.get("includeNoise").getAsBoolean());
        assertTrue(noNoise.get("deduped").getAsBoolean());
        JsonArray entries = noNoise.getAsJsonArray("entries");
        JsonObject firstJei = entries.get(0).getAsJsonObject();
        JsonObject summaryJei = entries.get(1).getAsJsonObject();
        assertFalse(firstJei.has("isBurstSummary"));
        assertTrue(summaryJei.get("isBurstSummary").getAsBoolean());
        assertEquals(3663, summaryJei.get("suppressedCount").getAsInt());
        assertEquals(3664, summaryJei.get("repeatCount").getAsInt());
        assertTrue(summaryJei.get("message").getAsString().startsWith("[x3663 suppressed]"));

        // With noise included: 6 entries and noise entry is tagged offline_auth
        JsonObject withNoise = appender.queryRecent(0L, 50, null, false, null, null, true, true);
        assertEquals(6, withNoise.get("count").getAsInt());
        assertEquals(OalgoMindLogNoiseFilter.TAG_OFFLINE_AUTH,
                withNoise.getAsJsonArray("entries").get(2).getAsJsonObject().get("noiseTag").getAsString());

        // Raw buffer view (dedupe=false) retains raw entries capped by MAX_RAW_BUFFER
        JsonObject raw = appender.queryRecent(0L, 600, null, false, null, null, true, false);
        assertFalse(raw.get("deduped").getAsBoolean());
        assertEquals(OalgoMindLogAppender.MAX_RAW_BUFFER, raw.get("count").getAsInt());

        // Stats expose raw vs deduped + noiseTag + lastRealError (not overwritten by offline_auth)
        JsonObject stats = appender.stats();
        assertEquals(3668L, stats.get("rawCaptured").getAsLong());
        assertEquals(3663L, stats.get("suppressedCount").getAsLong());
        assertEquals(1L, stats.get("noiseTotal").getAsLong());
        assertEquals(1L, stats.getAsJsonObject("countsByNoiseTag").get("offline_auth").getAsLong());
        assertTrue(stats.getAsJsonObject("lastRealError").get("logger").getAsString().contains("mezz.jei"));

        // Alternating A,B,A,B bursts stay batched until flushPendingBursts()
        appender.clear();
        assertEquals(0L, appender.getNoiseTotal());
        appender.record("WARN", "mod.ab", "main", "Warning alpha 1", null);
        appender.record("WARN", "mod.ab", "main", "Warning beta 1", null);
        appender.record("WARN", "mod.ab", "main", "Warning alpha 2", null);
        appender.record("WARN", "mod.ab", "main", "Warning beta 2", null);
        assertEquals(2, appender.size());
        assertEquals(2, appender.flushPendingBursts());
        assertEquals(4, appender.size());
        assertTrue(published.contains("error:ERROR"));
    }

    // -------------------------------------------------------------------------
    // 2. AudioSenseEngine: MC 26.4 singular "block" + piston & note block
    // -------------------------------------------------------------------------

    @Test
    void audioSenseCapturesPistonAndNoteBlockWithMc264Sources() {
        assertEquals("MACHINE", AudioSenseEngine.classifySound("minecraft:block.piston.extend", "block"));
        assertEquals("MACHINE", AudioSenseEngine.classifySound("minecraft:block.piston.extend", "blocks"));
        assertEquals("BLOCK", AudioSenseEngine.classifySound("minecraft:block.note_block.pling", "record"));
        assertEquals("BLOCK", AudioSenseEngine.classifySound("minecraft:block.stone.break", "block"));
        assertEquals("BLOCK", AudioSenseEngine.classifySound("minecraft:block.stone.break", "blocks"));

        AudioSenseEngine engine = new AudioSenseEngine(16, 50L);
        AudioEvent piston = engine.recordSound(
                "minecraft:block.piston.extend", "block", "Piston moves",
                -252.5, -60.0, -249.5, 1.0f, 1.0f, false, false,
                -249.5, -60.0, -249.5, 0.0f, 10_000L);
        AudioEvent noteBlock = engine.recordSound(
                "minecraft:block.note_block.pling", "record", "Note Block plays",
                -249.5, -60.0, -244.5, 1.0f, 1.0f, false, false,
                -249.5, -60.0, -249.5, 0.0f, 10_100L);

        assertNotNull(piston);
        assertEquals("MACHINE", piston.category());
        assertEquals(90.0, piston.relativeBearingDeg(), EPS);
        assertEquals(3.0, piston.distance(), EPS);
        assertEquals("Piston moves", piston.subtitle());

        assertNotNull(noteBlock);
        assertEquals("BLOCK", noteBlock.category());
        assertEquals(0.0, noteBlock.relativeBearingDeg(), EPS);
        assertEquals(5.0, noteBlock.distance(), EPS);

        // Ring buffer cursor returns both events cleanly without off-by-one drop
        List<AudioEvent> sinceBefore = engine.recentEvents(9_999L, 10, null, 0.0);
        assertEquals(2, sinceBefore.size());
        assertEquals("minecraft:block.piston.extend", sinceBefore.get(0).soundId());
        assertEquals("minecraft:block.note_block.pling", sinceBefore.get(1).soundId());

        List<AudioEvent> sincePiston = engine.recentEvents(10_000L, 10, null, 0.0);
        assertEquals(1, sincePiston.size());
        assertEquals("minecraft:block.note_block.pling", sincePiston.get(0).soundId());
    }

    // -------------------------------------------------------------------------
    // 3. Pathfinder3D: exact Pass-1 (-248,-60,-232) lava pit + diagonal/parkour
    // -------------------------------------------------------------------------

    @Test
    void pathfinderAvoidsPass1LavaPitWallAndDiagonalCornerClipping() {
        // Exact Pass-1 motor_nav arena at y=-60 flat world:
        // start=(-250,-60,-234), lava pit fill x in [-251..-249], y=-61, z in [-232..-231],
        // stone wall fill x in [-252..-248], y in [-60..-58], z=-230, goal=(-250,-60,-225)
        SyntheticWorld w = new SyntheticWorld(-260, -240, -64, -50, -240, -220).fillFloor(-61);
        for (int x = -251; x <= -249; x++) {
            for (int z = -232; z <= -231; z++) {
                w.setLava(x, -61, z);
            }
        }
        for (int x = -252; x <= -248; x++) {
            for (int y = -60; y <= -58; y++) {
                w.setSolid(x, y, -230);
            }
        }

        MovementGoal goal = new MovementGoal(-250, -60, -225, 0.5, false, false, false, true, true, 600);
        PlanResult res = Pathfinder3D.findPath(w, -250, -60, -234, goal, new PlanOptions(4000, true));

        assertTrue(res.reached(), "Should detour cleanly around Pass-1 lava pit and wall");
        assertFalse(res.partial());

        List<PathNode> wps = res.waypoints();
        for (int i = 0; i < wps.size(); i++) {
            PathNode n = wps.get(i);
            assertFalse(w.isLava(n.x(), n.y(), n.z()), "Feet entered lava at " + n);
            assertFalse(w.isLava(n.x(), n.y() + 1, n.z()), "Head entered lava at " + n);
            assertFalse(w.isLava(n.x(), n.y() - 1, n.z()), "Floor is lava at " + n);
            assertFalse(n.x() >= -252 && n.x() <= -248 && n.z() == -230 && n.y() <= -58,
                    "Clipped into wall at " + n);
            // Regression assertion: Pass-1 stepped (-249,-60,-233) -> (-248,-60,-232) clipping (-249,-61,-232) lava!
            assertFalse(n.x() == -248 && n.y() == -60 && n.z() == -232,
                    "Must not route onto Pass-1 failing diagonal cell (-248,-60,-232)");
            if (i > 0) {
                PathNode prev = wps.get(i - 1);
                int dx = n.x() - prev.x();
                int dz = n.z() - prev.z();
                if (Math.abs(dx) == 1 && Math.abs(dz) == 1) {
                    assertFalse(w.isLava(prev.x() + dx, n.y() - 1, prev.z()),
                            "Diagonal move clipped lava corner floor: " + prev + " -> " + n);
                    assertFalse(w.isLava(prev.x(), n.y() - 1, prev.z() + dz),
                            "Diagonal move clipped lava corner floor: " + prev + " -> " + n);
                }
            }
        }
    }

    @Test
    void pathfinderForbidsDiagonalHazardsRecessedParkourLavaAndHazardGoals() {
        // 1. Diagonal squeeze between two hazard floors (lava, fire, magma, cactus, powder snow)
        String[] kinds = {"lava", "fire", "magma", "cactus", "powder_snow"};
        for (String kind : kinds) {
            SyntheticWorld diag = new SyntheticWorld(-2, 4, -64, -55, -2, 4).fillFloor(-61);
            // Block cardinal routes except diagonal gap (0,-60,0) -> (1,-60,1) flanked by hazards at (1,-61,0) & (0,-61,1)
            diag.setSolid(2, -60, 0).setSolid(2, -59, 0);
            diag.setSolid(0, -60, 2).setSolid(0, -59, 2);
            diag.setSolid(-1, -60, 0).setSolid(-1, -59, 0);
            diag.setSolid(0, -60, -1).setSolid(0, -59, -1);
            diag.setSolid(2, -60, 1).setSolid(2, -59, 1);
            diag.setSolid(1, -60, 2).setSolid(1, -59, 2);
            applyHazard(diag, kind, 1, -61, 0);
            applyHazard(diag, kind, 0, -61, 1);

            MovementGoal goal = new MovementGoal(1, -60, 1, 0.25, false, false, false, false, true, 200);
            PlanResult r = Pathfinder3D.findPath(diag, 0, -60, 0, goal);
            assertFalse(r.reached(), "Must forbid diagonal move cutting over " + kind + " corner floors");
        }

        // 2. Parkour over recessed lava (y-3) must be refused while safe void gap passes
        SyntheticWorld recessed = new SyntheticWorld(-1, 6, -64, -55, -1, 1);
        for (int x = -1; x <= 6; x++) {
            if (x == 2 || x == 3) {
                recessed.setLava(x, -63, 0); // recessed 2 blocks below surface floor (-61)
            } else {
                recessed.setSolid(x, -61, 0);
            }
        }
        PlanResult recessedRes = Pathfinder3D.findPath(
                recessed, 0, -60, 0,
                new MovementGoal(5, -60, 0, 0.5, false, false, false, true, true, 200));
        assertFalse(recessedRes.reached(), "Parkour over recessed lava must be refused");

        SyntheticWorld safeGap = new SyntheticWorld(-1, 6, -64, -55, -1, 1);
        for (int x = -1; x <= 6; x++) {
            if (x != 2 && x != 3) {
                safeGap.setSolid(x, -61, 0);
            }
        }
        assertTrue(Pathfinder3D.findPath(
                safeGap, 0, -60, 0,
                new MovementGoal(5, -60, 0, 0.5, false, false, false, true, true, 200)).reached(),
                "Safe void gap parkour must remain allowed");

        // 3. Hazard at goal head (y+1) or floor (y-1) must refuse goal arrival
        SyntheticWorld headLava = new SyntheticWorld(-1, 5, -64, -55, -1, 1).fillFloor(-61);
        headLava.setLava(3, -59, 0);
        assertFalse(Pathfinder3D.findPath(
                headLava, 0, -60, 0,
                new MovementGoal(3, -60, 0, 1.0, false, false, false, false, true, 200)).reached());

        SyntheticWorld floorLava = new SyntheticWorld(-1, 5, -64, -55, -1, 1).fillFloor(-61);
        floorLava.setLava(3, -61, 0);
        assertFalse(Pathfinder3D.findPath(
                floorLava, 0, -60, 0,
                new MovementGoal(3, -60, 0, 1.0, false, false, false, false, true, 200)).reached());

        // 4. Flight skimming directly over lava floor must be refused
        assertFalse(Pathfinder3D.findPath(
                floorLava, 2, -60, 0,
                new MovementGoal(3, -60, 0, 0.25, false, false, true, false, true, 200)).reached());

        // 5. Digging down into magma must be refused
        SyntheticWorld digDown = new SyntheticWorld(-1, 2, -64, -55, -1, 1).fillFloor(-61);
        digDown.setMagma(0, -62, 0);
        assertFalse(Pathfinder3D.findPath(
                digDown, 0, -60, 0,
                new MovementGoal(0, -61, 0, 0.25, true, false, false, false, true, 200)).reached());

        // 6. Water sitting over magma must be refused on water-drop
        SyntheticWorld magmaWater = new SyntheticWorld(-1, 4, -64, -55, -1, 1);
        magmaWater.setSolid(0, -59, 0);
        magmaWater.setWater(1, -60, 0);
        magmaWater.setMagma(1, -61, 0);
        assertFalse(Pathfinder3D.findPath(
                magmaWater, 0, -58, 0,
                new MovementGoal(1, -60, 0, 0.25, false, false, false, false, true, 200)).reached());
    }

    private static void applyHazard(SyntheticWorld w, String kind, int x, int y, int z) {
        switch (kind) {
            case "lava" -> w.setLava(x, y, z);
            case "fire" -> w.setFire(x, y, z);
            case "magma" -> w.setMagma(x, y, z);
            case "cactus" -> w.setCactus(x, y, z);
            case "powder_snow" -> w.setPowderSnow(x, y, z);
            default -> throw new IllegalArgumentException(kind);
        }
    }

    // -------------------------------------------------------------------------
    // 4. SafeMinerTask: y=-60 flat-world vein + lethal refusals + tool guards
    // -------------------------------------------------------------------------

    @Test
    void safeMinerApprovesFlatWorldIronVeinAndRefusesLethalHazards() {
        Set<BlockPos3> ores = Set.of(
                new BlockPos3(-226, -59, -236),
                new BlockPos3(-226, -60, -236),
                new BlockPos3(-225, -60, -236)
        );
        BlockClassifier flatWorld = (x, y, z) -> {
            if (ores.contains(new BlockPos3(x, y, z))) {
                return "minecraft:iron_ore";
            }
            if (y == -64) {
                return "minecraft:bedrock";
            }
            if (y <= -61) {
                return "minecraft:stone";
            }
            return "minecraft:air";
        };
        for (BlockPos3 p : ores) {
            HazardReport report = SafeMinerTask.evaluateSafetyAt(p.x(), p.y(), p.z(), flatWorld, -64, 320, false);
            assertTrue(report.safe(), "Flat-world safe ore must pass at " + p + ": " + report.detail());
            assertTrue(SafeMinerTask.isSafeToBreak(report));
            assertTrue(report.reasons().isEmpty());
        }

        // Lethal lava adjacent, overhead gravel, and void drop remain refused even with allowWater=true
        BlockClassifier lethalLava = (x, y, z) ->
                (x == -226 && y == -59 && z == -235) ? "minecraft:lava" : flatWorld.blockIdAt(x, y, z);
        HazardReport lavaRep = SafeMinerTask.evaluateSafetyAt(-226, -59, -236, lethalLava, -64, 320, true);
        assertFalse(lavaRep.safe());
        assertFalse(SafeMinerTask.isSafeToBreak(lavaRep));
        assertTrue(lavaRep.hasReason(HazardReason.LAVA_ADJACENT));

        BlockClassifier lethalGravel = (x, y, z) ->
                (x == -226 && y == -58 && z == -236) ? "minecraft:gravel" : flatWorld.blockIdAt(x, y, z);
        HazardReport gravelRep = SafeMinerTask.evaluateSafetyAt(-226, -59, -236, lethalGravel, -64, 320, true);
        assertFalse(gravelRep.safe());
        assertTrue(gravelRep.hasReason(HazardReason.OVERHEAD_GRAVEL));

        BlockClassifier lethalVoid = (x, y, z) -> {
            if (x == -226 && z == -236 && y <= -61 && y >= -64) {
                return "minecraft:air";
            }
            return "minecraft:stone";
        };
        HazardReport voidRep = SafeMinerTask.evaluateSafetyAt(-226, -60, -236, lethalVoid, -64, 320, true);
        assertFalse(voidRep.safe());
        assertTrue(voidRep.hasReason(HazardReason.VOID_BELOW));

        // Tool swap guard & accurate NO_SUITABLE_TOOL diagnostics
        assertFalse(SafeMinerTask.shouldSwapToolFromMain(false, true, false, true, 10.0, 0.0));
        assertFalse(SafeMinerTask.shouldSwapToolFromMain(true, true, false, false, 10.0, 0.0));
        assertTrue(SafeMinerTask.shouldSwapToolFromMain(true, true, false, true, 5.0, 8.0));
        assertTrue(SafeMinerTask.shouldSwapToolFromMain(true, false, false, false, 9.0, 7.0));
        assertFalse(SafeMinerTask.shouldSwapToolFromMain(true, false, false, false, 7.5, 7.0));

        assertTrue(SafeMinerTask.describeMissingTool("iron_ore", false, false, 10)
                .contains("No suitable tool found in inventory"));
        assertTrue(SafeMinerTask.describeMissingTool("minecraft:iron_ore", true, false, 10)
                .contains("low-durability"));
        assertTrue(SafeMinerTask.describeMissingTool("minecraft:iron_ore", false, true, 10)
                .contains("open container menu blocks swapping"));
    }

    // -------------------------------------------------------------------------
    // 5. SurvivalReflexEngine: InventoryMenu slots & auto-eat trigger
    // -------------------------------------------------------------------------

    @Test
    void survivalReflexSlotMappingAndAutoEatTrigger() {
        assertEquals(5, SurvivalReflexEngine.INVENTORY_ARMOR_MENU_SLOT_HEAD);
        assertEquals(6, SurvivalReflexEngine.INVENTORY_ARMOR_MENU_SLOT_CHEST);
        assertEquals(7, SurvivalReflexEngine.INVENTORY_ARMOR_MENU_SLOT_LEGS);
        assertEquals(8, SurvivalReflexEngine.INVENTORY_ARMOR_MENU_SLOT_FEET);
        assertEquals(45, SurvivalReflexEngine.INVENTORY_OFFHAND_MENU_SLOT);

        for (int hotbar = 0; hotbar < 9; hotbar++) {
            assertEquals(36 + hotbar, SurvivalReflexEngine.toInventoryMenuSlot(hotbar));
        }
        for (int main = 9; main < 36; main++) {
            assertEquals(main, SurvivalReflexEngine.toInventoryMenuSlot(main));
        }
        assertEquals(45, SurvivalReflexEngine.toInventoryMenuSlot(40));

        assertEquals(5, SurvivalReflexEngine.armorMenuSlotForName("head"));
        assertEquals(5, SurvivalReflexEngine.armorMenuSlotForName("HELMET"));
        assertEquals(6, SurvivalReflexEngine.armorMenuSlotForName("chestplate"));
        assertEquals(7, SurvivalReflexEngine.armorMenuSlotForName("legs"));
        assertEquals(8, SurvivalReflexEngine.armorMenuSlotForName("boots"));
        assertEquals(45, SurvivalReflexEngine.armorMenuSlotForName("offhand"));
        assertEquals(45, SurvivalReflexEngine.armorMenuSlotForName("shield"));
        assertEquals(-1, SurvivalReflexEngine.armorMenuSlotForName("unknown"));
        assertEquals(-1, SurvivalReflexEngine.armorMenuSlotForName(null));

        // Auto-eat trigger matching Pass-1 threshold=18 and default threshold=14
        assertTrue(SurvivalReflexEngine.shouldEat(18, 20.0f, 20.0f, 18, 0.85f, true, false));
        assertFalse(SurvivalReflexEngine.shouldEat(19, 20.0f, 20.0f, 18, 0.85f, true, false));
        assertTrue(SurvivalReflexEngine.shouldEat(19, 15.0f, 20.0f, 14, 0.85f, true, false));
        assertFalse(SurvivalReflexEngine.shouldEat(18, 20.0f, 20.0f, 18, 0.85f, true, true));
        assertFalse(SurvivalReflexEngine.shouldEat(10, 10.0f, 20.0f, 18, 0.85f, false, false));
        assertFalse(SurvivalReflexEngine.shouldEat(20, 8.0f, 20.0f, 18, 0.85f, true, false));
        assertTrue(SurvivalReflexEngine.chooseBestFoodScore("minecraft:cooked_beef", 8, 12.8f, false, false)
                > SurvivalReflexEngine.chooseBestFoodScore("minecraft:rotten_flesh", 4, 0.8f, false, false));
    }

    // -------------------------------------------------------------------------
    // 6. CraftingEngine: log -> planks -> table UI plan & container edge cases
    // -------------------------------------------------------------------------

    @Test
    void craftingEngineLogToPlanksToTablePlanAndEdgeCases() {
        List<Recipe> recipes = CraftingEngine.defaultVanillaRecipes();

        // 1 oak_log -> 4 oak_planks -> 1 crafting_table (all in 2x2 inventory grid)
        CraftPlan plan = CraftingEngine.planCrafting(
                "minecraft:crafting_table", 1, Map.of("minecraft:oak_log", 1), recipes);
        assertTrue(plan.feasible(), "1 oak log must produce 1 crafting_table: " + plan.notes());
        assertFalse(plan.cycleDetected());
        assertTrue(plan.missingRawMaterials().isEmpty());
        assertEquals(2, plan.steps().size());
        CraftStep step1 = plan.steps().get(0);
        CraftStep step2 = plan.steps().get(1);
        assertEquals("minecraft:oak_planks", step1.outputItem());
        assertEquals(4, step1.totalProduced());
        assertEquals("inventory_2x2", step1.station());
        assertEquals("minecraft:crafting_table", step2.outputItem());
        assertEquals("inventory_2x2", step2.station());
        assertTrue(plan.remainingInventory().isEmpty()
                || plan.remainingInventory().getOrDefault("minecraft:oak_planks", 0) == 0);

        // Missing log case reported cleanly
        CraftPlan missing = CraftingEngine.planCrafting("minecraft:crafting_table", 1, Map.of(), recipes);
        assertFalse(missing.feasible());
        assertEquals(1, missing.missingRawMaterials().getOrDefault("minecraft:oak_log", 0));

        // 2x2 slot mapping for crafting table
        Recipe tableRecipe = recipes.stream()
                .filter(r -> r.outputItem().equals("minecraft:crafting_table"))
                .findFirst().orElseThrow();
        Map<Integer, String> tableSlots = CraftingEngine.mapRecipeToMenuSlots(tableRecipe, 2, 2);
        assertEquals(4, tableSlots.size());
        for (int s = 1; s <= 4; s++) {
            assertEquals("minecraft:oak_planks", tableSlots.get(s));
        }

        // Tag & item ID normalization edge cases
        assertEquals("#minecraft:oak_logs", CraftingEngine.normalizeItemId("#oak_logs"));
        assertEquals("#minecraft:oak_logs", CraftingEngine.normalizeItemId("tag:oak_logs"));
        assertEquals("#forge:logs", CraftingEngine.normalizeItemId("tag:forge:logs"));
        assertEquals("minecraft:oak_log", CraftingEngine.normalizeItemId("oak_log"));
        assertEquals("", CraftingEngine.normalizeItemId("#"));
        assertEquals("", CraftingEngine.normalizeItemId("tag:"));
        assertEquals("", CraftingEngine.normalizeItemId("minecraft:air"));
        assertTrue(CraftingEngine.isTagToken("#minecraft:oak_logs"));
        assertTrue(CraftingEngine.isTagToken("tag:oak_logs"));
        assertFalse(CraftingEngine.isTagToken("minecraft:oak_log"));
        assertTrue(CraftingEngine.matchesIngredientToken("#minecraft:oak_logs", "minecraft:oak_log"));
        assertTrue(CraftingEngine.matchesIngredientToken("#minecraft:logs", "minecraft:spruce_log"));
        assertTrue(CraftingEngine.matchesIngredientToken("#minecraft:planks", "minecraft:oak_planks"));
        assertFalse(CraftingEngine.matchesIngredientToken("#minecraft:oak_logs", "minecraft:cobblestone"));

        // Container safety & atomic-burst helpers
        assertTrue(CraftingEngine.isValidHotbarIndex(0));
        assertTrue(CraftingEngine.isValidHotbarIndex(8));
        assertFalse(CraftingEngine.isValidHotbarIndex(-1));
        assertFalse(CraftingEngine.isValidHotbarIndex(9));

        assertTrue(CraftingEngine.shouldFallbackToSwap(1, 1, 1, false));
        assertFalse(CraftingEngine.shouldFallbackToSwap(1, 1, 0, false));
        assertFalse(CraftingEngine.shouldFallbackToSwap(1, 1, 1, true));
        assertFalse(CraftingEngine.shouldFallbackToSwap(2, 1, 1, false));
        assertFalse(CraftingEngine.shouldFallbackToSwap(1, 2, 1, false));

        assertFalse(CraftingEngine.isFillStalled(11, 12));
        assertTrue(CraftingEngine.isFillStalled(12, 12));
        assertTrue(CraftingEngine.isFillStalled(1, 0));

        assertTrue(CraftingEngine.shouldUseExactSingleCraftTake(true, 1, 1));
        assertTrue(CraftingEngine.shouldUseExactSingleCraftTake(false, 4, 1));
        assertFalse(CraftingEngine.shouldUseExactSingleCraftTake(false, 1, 1));

        List<Integer> ordered = List.of(1, 2, 3, 4);
        Map<Integer, String> targets = new HashMap<>();
        targets.put(1, "minecraft:oak_planks");
        targets.put(2, "minecraft:oak_planks");
        targets.put(3, "minecraft:oak_planks");
        targets.put(4, "minecraft:stick");
        assertEquals(3, CraftingEngine.countConsecutiveMatchingSlots(ordered, targets, 0, 9));
        assertEquals(2, CraftingEngine.countConsecutiveMatchingSlots(ordered, targets, 0, 2));
        assertEquals(1, CraftingEngine.countConsecutiveMatchingSlots(ordered, targets, 3, 9));
        assertEquals(0, CraftingEngine.countConsecutiveMatchingSlots(ordered, targets, 4, 9));
    }

    // -------------------------------------------------------------------------
    // 7. NavigationTask: arrival & replan termination (+ Pass-1 1.81m geometry)
    // -------------------------------------------------------------------------

    @Test
    void navigationTaskArrivalAndReplanToleranceHelpers() throws Exception {
        // Reproduce Pass-1 geometry: goal (-249.5,-60.0,-224.5) tol=1.5, player (-248.21,-60.0,-225.76) dist=1.81m
        MovementGoal orig = new MovementGoal(-249.5, -60.0, -224.5, 1.5, false, false, false, true, true, 400);
        SyntheticWorld flat = new SyntheticWorld(-255, -245, -64, -55, -230, -220).fillFloor(-61);
        PlanResult raw = Pathfinder3D.findPath(flat, -249, -60, -226, orig);
        assertTrue(raw.reached(), "Floored block distance sqrt(2)=1.414 <= 1.5");
        assertEquals(1, raw.waypoints().size(), "Reproduces Pass-1 single-START plan");

        // Refined tolerance tightens 1.5 -> 0.5 so planner steps safely closer into (-250,-60,-225)
        MovementGoal refined = (MovementGoal) invokeNavStatic(
                "refinedToleranceGoal",
                new Class<?>[]{MovementGoal.class, Vec3.class},
                orig, new Vec3(-249.5, -60.0, -224.5));
        assertNotNull(refined);
        assertEquals(0.5, refined.tolerance(), EPS);
        assertTrue(refined.avoidHazards());
        PlanResult refinedPlan = Pathfinder3D.findPath(flat, -249, -60, -226, refined);
        assertTrue(refinedPlan.reached());
        assertTrue(refinedPlan.waypoints().size() > 1, "Refined plan must advance closer to goal block");

        // Already-tight tolerance (< 1.0) does not over-refine
        MovementGoal tight = new MovementGoal(0, 0, 0, 0.5, false, false, false, true, true, 100);
        assertNull(invokeNavStatic(
                "refinedToleranceGoal",
                new Class<?>[]{MovementGoal.class, Vec3.class},
                tight, new Vec3(0, 0, 0)));

        // Final waypoint threshold tightens WALK/SPRINT/DOOR to 0.28 when outside tolerance
        assertEquals(0.28, (double) invokeNavStatic(
                "waypointReachThresholdXZ",
                new Class<?>[]{Action.class, boolean.class, boolean.class, double.class, double.class},
                Action.WALK, true, false, 1.81, 1.5), EPS);
        assertEquals(0.28, (double) invokeNavStatic(
                "waypointReachThresholdXZ",
                new Class<?>[]{Action.class, boolean.class, boolean.class, double.class, double.class},
                Action.SPRINT, true, false, 1.81, 1.5), EPS);
        assertEquals(0.55, (double) invokeNavStatic(
                "waypointReachThresholdXZ",
                new Class<?>[]{Action.class, boolean.class, boolean.class, double.class, double.class},
                Action.WALK, false, false, 1.81, 1.5), EPS);
        assertEquals(0.55, (double) invokeNavStatic(
                "waypointReachThresholdXZ",
                new Class<?>[]{Action.class, boolean.class, boolean.class, double.class, double.class},
                Action.WALK, true, true, 1.81, 1.5), EPS);
        assertEquals(0.55, (double) invokeNavStatic(
                "waypointReachThresholdXZ",
                new Class<?>[]{Action.class, boolean.class, boolean.class, double.class, double.class},
                Action.WALK, true, false, 1.2, 1.5), EPS);

        // Arrival slack accepts 1.81m ONLY when voxel plan reached and no closer safe path exists
        assertTrue((boolean) invokeNavStatic(
                "isWithinArrivalTolerance",
                new Class<?>[]{double.class, double.class, boolean.class, boolean.class},
                1.81, 1.5, true, false));
        assertFalse((boolean) invokeNavStatic(
                "isWithinArrivalTolerance",
                new Class<?>[]{double.class, double.class, boolean.class, boolean.class},
                1.81, 1.5, false, false));
        assertFalse((boolean) invokeNavStatic(
                "isWithinArrivalTolerance",
                new Class<?>[]{double.class, double.class, boolean.class, boolean.class},
                1.81, 1.5, true, true));
        assertFalse((boolean) invokeNavStatic(
                "isWithinArrivalTolerance",
                new Class<?>[]{double.class, double.class, boolean.class, boolean.class},
                2.5, 1.5, true, false));
        assertTrue((boolean) invokeNavStatic(
                "isWithinArrivalTolerance",
                new Class<?>[]{double.class, double.class, boolean.class, boolean.class},
                1.4, 1.5, false, true));
    }

    private static Object invokeNavStatic(String name, Class<?>[] paramTypes, Object... args) throws Exception {
        Method m = NavigationTask.class.getDeclaredMethod(name, paramTypes);
        m.setAccessible(true);
        return m.invoke(null, args);
    }

    // -------------------------------------------------------------------------
    // 8. PlayerTelemetryCollector & BlockInteractionEngine Thread B helpers
    // -------------------------------------------------------------------------

    @Test
    void telemetryFormatCoordsAndBlockInteractionHelpers() {
        assertEquals("-249.5,-60.0,-224.5", PlayerTelemetryCollector.formatCoords(-249.5, -60.0, -224.5));
        assertEquals("0.0,0.0,0.0", PlayerTelemetryCollector.formatCoords(Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY));

        assertEquals(Direction.NORTH, BlockInteractionEngine.parseDirection("-Z"));
        assertEquals(Direction.SOUTH, BlockInteractionEngine.parseDirection("+Z"));
        assertEquals(Direction.EAST, BlockInteractionEngine.parseDirection("+X"));
        assertEquals(Direction.WEST, BlockInteractionEngine.parseDirection("-X"));
        assertEquals(Direction.UP, BlockInteractionEngine.parseDirection("+Y"));
        assertEquals(Direction.DOWN, BlockInteractionEngine.parseDirection("-Y"));
        assertNull(BlockInteractionEngine.parseDirection("bogus"));

        assertTrue(BlockInteractionEngine.shouldClearHandForInteract(false, "", false, true, true));
        assertFalse(BlockInteractionEngine.shouldClearHandForInteract(true, "", false, true, true));
        assertFalse(BlockInteractionEngine.shouldClearHandForInteract(false, "minecraft:wrench", false, true, true));
        assertFalse(BlockInteractionEngine.shouldClearHandForInteract(false, "", true, false, true));

        assertTrue(BlockInteractionEngine.shouldForceNoSneak(true, true, false));
        assertFalse(BlockInteractionEngine.shouldForceNoSneak(true, true, true));
        assertFalse(BlockInteractionEngine.shouldForceNoSneak(true, false, false));

        assertTrue(BlockInteractionEngine.isLikelyBlockingItem("create:wrench", false));
        assertTrue(BlockInteractionEngine.isLikelyBlockingItem("minecraft:stone", true));
        assertFalse(BlockInteractionEngine.isLikelyBlockingItem("minecraft:apple", false));

        assertTrue(BlockInteractionEngine.isBetterCameraFallback(true, false, 9.0, false, true, 1.0));
        assertTrue(BlockInteractionEngine.isBetterCameraFallback(true, true, 9.0, true, false, 1.0));
        assertTrue(BlockInteractionEngine.isBetterCameraFallback(true, true, 2.0, true, true, 4.0));
    }

    // -------------------------------------------------------------------------
    // 9. Pass-3 regression helpers: CombatWeaponController, SafeMinerTask, CraftingEngine
    // -------------------------------------------------------------------------

    @Test
    void combatWeaponKeyMappingGuardsCrossModHijacks() {
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.pointblack.scope_switch", "key.categories.pointblack", "jeg", "scope", "aim"));
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.goety.ceaseFire", "key.categories.goety", "jeg", "fire", "shoot"));
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.pointblack.scope_switch", "key.categories.pointblack", "pointblank", "scope"));
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.jeg.fire_mode", "key.categories.jeg", "jeg", "fire"));
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.jeg.reload_all", "key.categories.jeg", "jeg", "reload"));
        assertFalse(CombatWeaponController.matchesModKeyMapping(
                "key.goety.ceaseFire", "key.categories.goety", "generic", "fire"));
        assertTrue(CombatWeaponController.matchesModKeyMapping(
                "key.jeg.reload", "key.categories.jeg", "jeg", "reload"));
        assertTrue(CombatWeaponController.matchesModKeyMapping(
                "key.pointblack.reload", "key.categories.pointblack", "pointblank", "reload"));
        assertTrue(CombatWeaponController.matchesModKeyMapping(
                "key.tacz.shoot.desc", "key.categories.tacz", "tacz", "shoot"));
        assertTrue(CombatWeaponController.matchesModKeyMapping(
                "key.nukateam.reload", "key.categories.nukateam", "ntgl", "reload"));
    }

    @Test
    void safeMinerShieldAndCraftingFastBenchHelpers() {
        // SafeMinerTask.shouldShieldDestroyProgress
        assertFalse(SafeMinerTask.shouldShieldDestroyProgress(false, false, false, false, false));
        assertFalse(SafeMinerTask.shouldShieldDestroyProgress(true, false, true, true, true));
        assertTrue(SafeMinerTask.shouldShieldDestroyProgress(true, false, false, false, true));
        assertTrue(SafeMinerTask.shouldShieldDestroyProgress(true, false, true, false, true));
        assertTrue(SafeMinerTask.shouldShieldDestroyProgress(true, true, true, true, true));
        assertTrue(SafeMinerTask.shouldShieldDestroyProgress(true, false, true, true, false));

        // CraftingEngine FastWorkbench blind-screen detection & single-craft commit count
        assertTrue(CraftingEngine.isFastBenchBlindScreen(true, false, false, false));
        assertTrue(CraftingEngine.isFastBenchBlindScreen(true, false, false, true));
        assertFalse(CraftingEngine.isFastBenchBlindScreen(true, false, true, false));
        assertTrue(CraftingEngine.isFastBenchBlindScreen(false, true, false, false));
        assertFalse(CraftingEngine.isFastBenchBlindScreen(false, true, false, true));
        assertFalse(CraftingEngine.isFastBenchBlindScreen(false, false, false, false));

        assertEquals(1, CraftingEngine.computeCompletedCraftsForTake(true, 16));
        assertEquals(16, CraftingEngine.computeCompletedCraftsForTake(false, 16));
        assertEquals(1, CraftingEngine.computeCompletedCraftsForTake(false, 0));
    }
}
