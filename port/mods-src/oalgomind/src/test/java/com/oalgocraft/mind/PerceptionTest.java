package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.mind.api.AudioEvent;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.SpatialSnapshot;
import com.oalgocraft.mind.api.UiSnapshot;
import com.oalgocraft.mind.motor.UiController;
import com.oalgocraft.mind.perception.AudioSenseEngine;
import com.oalgocraft.mind.perception.EntityRadar;
import com.oalgocraft.mind.perception.HazardAnalyzer;
import com.oalgocraft.mind.perception.ModUiAdapters;
import com.oalgocraft.mind.perception.PanoramaScanner;
import com.oalgocraft.mind.perception.PlayerTelemetryCollector;
import com.oalgocraft.mind.perception.RaycastInspector;
import com.oalgocraft.mind.perception.SpatialGridScanner;
import com.oalgocraft.mind.perception.UiIntrospector;
import com.oalgocraft.mind.perception.VisionCaptureService;
import java.util.List;
import net.minecraft.nbt.ByteArrayTag;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.IntTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.LongArrayTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.world.inventory.ContainerInput;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class PerceptionTest {
    private static final double EPS = 1e-4;

    @BeforeEach
    void resetContext() {
        MindContext.get().resetForTests();
    }

    // -------------------------------------------------------------------------
    // AudioSenseEngine geometry, classification, dedup & ring buffer
    // -------------------------------------------------------------------------

    @Test
    void audioBearingMatchesMinecraftYawConvention() {
        // Player at origin facing South (yaw=0 -> +Z):
        // front=+Z (0), right=-X (+90), back=-Z (±180), left=+X (-90)
        Assertions.assertEquals(0.0, AudioSenseEngine.computeBearingDeg(0, 0, 0, 0, 10), EPS);
        Assertions.assertEquals(90.0, AudioSenseEngine.computeBearingDeg(0, 0, 0, -10, 0), EPS);
        Assertions.assertEquals(-90.0, AudioSenseEngine.computeBearingDeg(0, 0, 0, 10, 0), EPS);
        Assertions.assertEquals(180.0, Math.abs(AudioSenseEngine.computeBearingDeg(0, 0, 0, 0, -10)), EPS);

        // Player facing East (yaw=-90 -> +X): front=+X, right=+Z, back=-X, left=-Z
        Assertions.assertEquals(0.0, AudioSenseEngine.computeBearingDeg(5, 5, -90, 15, 5), EPS);
        Assertions.assertEquals(90.0, AudioSenseEngine.computeBearingDeg(5, 5, -90, 5, 15), EPS);
        Assertions.assertEquals(-90.0, AudioSenseEngine.computeBearingDeg(5, 5, -90, 5, -5), EPS);
        Assertions.assertEquals(180.0, Math.abs(AudioSenseEngine.computeBearingDeg(5, 5, -90, -5, 5)), EPS);

        // Player facing North (yaw=180 -> -Z): front=-Z, right=+X, left=-X
        Assertions.assertEquals(0.0, AudioSenseEngine.computeBearingDeg(0, 0, 180, 0, -10), EPS);
        Assertions.assertEquals(90.0, AudioSenseEngine.computeBearingDeg(0, 0, 180, 10, 0), EPS);
        Assertions.assertEquals(-90.0, AudioSenseEngine.computeBearingDeg(0, 0, 180, -10, 0), EPS);

        // Degenerate / non-finite safety
        Assertions.assertEquals(0.0, AudioSenseEngine.computeBearingDeg(3, 4, 45, 3, 4), EPS);
        Assertions.assertEquals(0.0, AudioSenseEngine.computeBearingDeg(Double.NaN, 0, 0, 1, 1), EPS);
    }

    @Test
    void audioElevationAndDistanceGeometry() {
        Assertions.assertEquals(0.0, AudioSenseEngine.computeElevationDeg(0, 64, 0, 10, 64, 0), EPS);
        Assertions.assertEquals(45.0, AudioSenseEngine.computeElevationDeg(0, 0, 0, 10, 10, 0), EPS);
        Assertions.assertEquals(-45.0, AudioSenseEngine.computeElevationDeg(0, 10, 0, 0, 0, 10), EPS);
        Assertions.assertEquals(90.0, AudioSenseEngine.computeElevationDeg(0, 0, 0, 0, 5, 0), EPS);
        Assertions.assertEquals(-90.0, AudioSenseEngine.computeElevationDeg(0, 5, 0, 0, 0, 0), EPS);
        Assertions.assertEquals(5.0, AudioSenseEngine.computeDistance(0, 0, 0, 3, 4, 0), EPS);
        Assertions.assertEquals(-170.0, AudioSenseEngine.wrapDegrees(190.0), EPS);
        Assertions.assertEquals(180.0, AudioSenseEngine.wrapDegrees(-180.0), EPS);
    }

    @Test
    void audioCategoryClassification() {
        // DANGER
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("minecraft:entity.creeper.primed", "hostile"));
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("minecraft:entity.generic.explode", "blocks"));
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("minecraft:block.lava.pop", "blocks"));
        Assertions.assertEquals("DANGER", AudioSenseEngine.classifySound("minecraft:entity.warden.sonic_boom", "hostile"));

        // GUNSHOT must beat generic "fire" token in DANGER
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("tacz:rifle_fire", "players"));
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("pointblank:m4a1_fire", "players"));
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("jeg:pistol_shoot", "players"));
        Assertions.assertEquals("GUNSHOT", AudioSenseEngine.classifySound("ntgl:shotgun_reload", "players"));

        // HOSTILE (including vanilla non-gun shooters)
        Assertions.assertEquals("HOSTILE", AudioSenseEngine.classifySound("minecraft:entity.zombie.ambient", "hostile"));
        Assertions.assertEquals("HOSTILE", AudioSenseEngine.classifySound("minecraft:entity.skeleton.shoot", "hostile"));
        Assertions.assertEquals("HOSTILE", AudioSenseEngine.classifySound("custom:growl", "hostile"));

        // MACHINE
        Assertions.assertEquals("MACHINE", AudioSenseEngine.classifySound("create:steam_engine", "blocks"));
        Assertions.assertEquals("MACHINE", AudioSenseEngine.classifySound("mekanism:crusher_hum", "blocks"));
        Assertions.assertEquals("MACHINE", AudioSenseEngine.classifySound("oritech:assembler_work", "blocks"));
        Assertions.assertEquals("MACHINE", AudioSenseEngine.classifySound("minecraft:block.piston.extend", "blocks"));

        // Other categories
        Assertions.assertEquals("FOOTSTEP", AudioSenseEngine.classifySound("minecraft:block.stone.step", "blocks"));
        Assertions.assertEquals("UI", AudioSenseEngine.classifySound("minecraft:ui.button.click", "ui"));
        Assertions.assertEquals("MUSIC", AudioSenseEngine.classifySound("minecraft:music.game", "music"));
        Assertions.assertEquals("VOICE", AudioSenseEngine.classifySound("minecraft:entity.villager.ambient", "neutral"));
        Assertions.assertEquals("AMBIENT", AudioSenseEngine.classifySound("minecraft:ambient.cave", "ambient"));
    }

    @Test
    void audioDedupAndRingBufferWork() {
        AudioSenseEngine engine = new AudioSenseEngine(2, 50L);
        AudioEvent first = engine.recordSound(
                "minecraft:entity.creeper.primed", "hostile", "Creeper hisses",
                0, 64, 10, 1.0f, 1.0f, false, false, 0, 64, 0, 0.0f, 1000L);
        Assertions.assertNotNull(first);
        Assertions.assertEquals("DANGER", first.category());
        Assertions.assertEquals(0.0, first.relativeBearingDeg(), EPS);

        // Identical sound within 50ms window is deduplicated
        AudioEvent dup = engine.recordSound(
                "minecraft:entity.creeper.primed", "hostile", "Creeper hisses",
                0, 64, 10, 1.0f, 1.0f, false, false, 0, 64, 0, 0.0f, 1020L);
        Assertions.assertNull(dup);

        // Past dedup window and overflow capacity (2)
        Assertions.assertNotNull(engine.recordSound(
                "tacz:ak47_fire", "players", "", -10, 64, 0, 1.0f, 1.0f, false, false, 0, 64, 0, 0.0f, 1060L));
        Assertions.assertNotNull(engine.recordSound(
                "create:press", "blocks", "", 10, 64, 0, 0.5f, 1.0f, false, false, 0, 64, 0, 0.0f, 1200L));

        List<AudioEvent> all = engine.recentEvents(0L, 10, null, 0.0);
        Assertions.assertEquals(2, all.size());
        Assertions.assertEquals("GUNSHOT", all.get(0).category());
        Assertions.assertEquals("MACHINE", all.get(1).category());
        Assertions.assertEquals(1, engine.recentEvents(0L, 10, "GUNSHOT", 0.9).size());
        Assertions.assertEquals(2, engine.clear());
        Assertions.assertTrue(engine.recentEvents(0L, 10, null, 0.0).isEmpty());
    }

    // -------------------------------------------------------------------------
    // HazardAnalyzer pure risk scoring
    // -------------------------------------------------------------------------

    @Test
    void hazardAnalyzerBlocksLavaAdjacent() {
        HazardAnalyzer.HazardReport report = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:stone",
                List.of("minecraft:stone", "minecraft:lava", "minecraft:stone"),
                List.of("minecraft:stone"),
                0,
                false,
                12
        );
        Assertions.assertFalse(report.safeToBreak());
        Assertions.assertTrue(report.riskScore() >= 80);
        Assertions.assertEquals("CRITICAL", report.riskLevel());
        Assertions.assertTrue(report.reasons().contains("LAVA_ADJACENT"));
        Assertions.assertEquals("SEAL_LAVA_FIRST", report.recommendation());
        Assertions.assertFalse(report.toJson().get("safeToBreak").getAsBoolean());
    }

    @Test
    void hazardAnalyzerBlocksGravelAndFluidOverhead() {
        HazardAnalyzer.HazardReport gravel = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:stone",
                List.of("minecraft:stone"),
                List.of("minecraft:gravel"),
                0,
                false,
                12
        );
        Assertions.assertFalse(gravel.safeToBreak());
        Assertions.assertTrue(gravel.reasons().contains("OVERHEAD_GRAVEL"));
        Assertions.assertTrue(gravel.riskScore() >= 60);
        Assertions.assertEquals("SUPPORT_OR_CLEAR_OVERHEAD", gravel.recommendation());

        HazardAnalyzer.HazardReport fallingFluid = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:stone",
                List.of("minecraft:stone"),
                List.of("minecraft:air"),
                true,
                0,
                false,
                12
        );
        Assertions.assertFalse(fallingFluid.safeToBreak());
        Assertions.assertTrue(fallingFluid.reasons().contains("OVERHEAD_FALLING_FLUID"));
    }

    @Test
    void hazardAnalyzerBlocksVoidDropAndLavaBelow() {
        HazardAnalyzer.HazardReport voidDrop = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:stone",
                List.of("minecraft:stone"),
                List.of("minecraft:stone"),
                12,
                false,
                12
        );
        Assertions.assertFalse(voidDrop.safeToBreak());
        Assertions.assertTrue(voidDrop.reasons().contains("VOID_BELOW"));
        Assertions.assertTrue(voidDrop.riskScore() >= 80);
        Assertions.assertEquals("ABORT_OR_BRIDGE_FLOOR", voidDrop.recommendation());

        HazardAnalyzer.HazardReport lavaBelow = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:stone",
                List.of("minecraft:stone"),
                List.of("minecraft:stone"),
                2,
                true,
                15
        );
        Assertions.assertFalse(lavaBelow.safeToBreak(), "Break 2 blocks above lava must be unsafe even when lit");
    }

    @Test
    void hazardAnalyzerApprovesSafeOreVein() {
        HazardAnalyzer.HazardReport safe = HazardAnalyzer.evaluateBreakRisk(
                "minecraft:deepslate_diamond_ore",
                List.of("minecraft:deepslate", "minecraft:deepslate", "minecraft:air"),
                List.of("minecraft:deepslate"),
                0,
                false,
                10
        );
        Assertions.assertTrue(safe.safeToBreak());
        Assertions.assertEquals(0, safe.riskScore());
        Assertions.assertEquals("SAFE", safe.riskLevel());
        Assertions.assertTrue(safe.reasons().isEmpty());
        Assertions.assertEquals("SAFE_TO_BREAK", safe.recommendation());

        Assertions.assertEquals(100, HazardAnalyzer.computeRiskScore(List.of("IN_LAVA", "OVERHEAD_GRAVEL")));
        Assertions.assertEquals("SAFE", HazardAnalyzer.riskLevelForScore(0));
    }

    // -------------------------------------------------------------------------
    // SpatialSnapshot bitmasks & palette JSON roundtrip + SpatialGridScanner helpers
    // -------------------------------------------------------------------------

    @Test
    void spatialSnapshotFlagBitmasksAndPaletteJsonRoundtrip() {
        int[] expectedFlags = {
                SpatialSnapshot.FLAG_SOLID,
                SpatialSnapshot.FLAG_WALKABLE,
                SpatialSnapshot.FLAG_CLIMBABLE,
                SpatialSnapshot.FLAG_WATER,
                SpatialSnapshot.FLAG_LAVA,
                SpatialSnapshot.FLAG_FIRE,
                SpatialSnapshot.FLAG_VOID_DROP,
                SpatialSnapshot.FLAG_FALLING_OVERHEAD,
                SpatialSnapshot.FLAG_MACHINE,
                SpatialSnapshot.FLAG_CONTAINER,
                SpatialSnapshot.FLAG_ORE,
                SpatialSnapshot.FLAG_CROP,
                SpatialSnapshot.FLAG_DOOR
        };
        int combined = 0;
        for (int i = 0; i < expectedFlags.length; i++) {
            Assertions.assertEquals(1 << i, expectedFlags[i], "Bit shift mismatch at index " + i);
            Assertions.assertEquals(0, combined & expectedFlags[i], "Overlapping flag bit at index " + i);
            combined |= expectedFlags[i];
        }

        List<String> palette = List.of("minecraft:air", "minecraft:stone", "minecraft:diamond_ore", "create:mechanical_press");
        int[] indices = {0, 1, 2, 3};
        int[] flags = {
                SpatialSnapshot.FLAG_WALKABLE,
                SpatialSnapshot.FLAG_SOLID,
                SpatialSnapshot.FLAG_SOLID | SpatialSnapshot.FLAG_ORE,
                SpatialSnapshot.FLAG_SOLID | SpatialSnapshot.FLAG_MACHINE
        };
        byte[] blockLight = {12, 0, 4, (byte) 15};
        byte[] skyLight = {(byte) 15, 0, 0, 8};
        List<String> hazards = List.of("lava: 1 voxels (nearest 3.0m at 10,60,10)");

        SpatialSnapshot snap = new SpatialSnapshot(10, 64, -20, 1, 0, 1, palette, indices, flags, blockLight, skyLight, hazards);
        String serialized = snap.toJson().toString();
        JsonObject decoded = JsonParser.parseString(serialized).getAsJsonObject();

        Assertions.assertEquals(10, decoded.get("originX").getAsInt());
        Assertions.assertEquals(64, decoded.get("originY").getAsInt());
        Assertions.assertEquals(-20, decoded.get("originZ").getAsInt());
        Assertions.assertEquals(3, decoded.get("sizeX").getAsInt());
        Assertions.assertEquals(1, decoded.get("sizeY").getAsInt());
        Assertions.assertEquals(3, decoded.get("sizeZ").getAsInt());

        JsonArray pal = decoded.getAsJsonArray("palette");
        Assertions.assertEquals(palette.size(), pal.size());
        for (int i = 0; i < palette.size(); i++) {
            Assertions.assertEquals(palette.get(i), pal.get(i).getAsString());
        }

        JsonArray idxArr = decoded.getAsJsonArray("indices");
        JsonArray flgArr = decoded.getAsJsonArray("flags");
        JsonArray blArr = decoded.getAsJsonArray("blockLight");
        JsonArray slArr = decoded.getAsJsonArray("skyLight");
        for (int i = 0; i < indices.length; i++) {
            Assertions.assertEquals(indices[i], idxArr.get(i).getAsInt());
            Assertions.assertEquals(flags[i], flgArr.get(i).getAsInt());
            Assertions.assertEquals(blockLight[i] & 0xFF, blArr.get(i).getAsInt());
            Assertions.assertEquals(skyLight[i] & 0xFF, slArr.get(i).getAsInt());
        }
        Assertions.assertEquals(hazards.get(0), decoded.getAsJsonArray("hazards").get(0).getAsString());
    }

    @Test
    void spatialGridScannerPureHelpers() {
        Assertions.assertEquals(SpatialSnapshot.FLAG_ORE, SpatialGridScanner.classifyIntrinsicFlags("minecraft:iron_ore"));
        Assertions.assertEquals(SpatialSnapshot.FLAG_MACHINE, SpatialGridScanner.classifyIntrinsicFlags("create:mechanical_press"));
        Assertions.assertEquals(0, SpatialGridScanner.classifyIntrinsicFlags("minecraft:pumpkin"));
        Assertions.assertEquals(0, SpatialGridScanner.classifyIntrinsicFlags("minecraft:stone_pressure_plate"));
        Assertions.assertEquals(SpatialSnapshot.FLAG_CONTAINER, SpatialGridScanner.classifyIntrinsicFlags("minecraft:chest"));
        Assertions.assertEquals(SpatialSnapshot.FLAG_LAVA, SpatialGridScanner.classifyIntrinsicFlags("minecraft:lava"));
        Assertions.assertTrue(SpatialGridScanner.isHazardBlockId("minecraft:magma_block"));
        Assertions.assertTrue(SpatialGridScanner.isFallingBlockId("minecraft:gravel"));
        Assertions.assertTrue(SpatialGridScanner.isWorkstationId("minecraft:crafting_table"));
        Assertions.assertEquals(12, SpatialGridScanner.clampRadius(-1, 12, 24));
        Assertions.assertEquals(24, SpatialGridScanner.clampRadius(99, 12, 24));
        Assertions.assertEquals(0, SpatialGridScanner.indexOf(0, 0, 0, 3, 2, 3));
        Assertions.assertEquals(9 + 3 + 2, SpatialGridScanner.indexOf(2, 1, 1, 3, 2, 3));
    }

    // -------------------------------------------------------------------------
    // UiSnapshot serialization schema & UiIntrospector summary
    // -------------------------------------------------------------------------

    @Test
    void uiSnapshotSerializationSchemaAndSummary() {
        UiSnapshot closed = UiSnapshot.closed();
        JsonObject closedJson = closed.toJson();
        Assertions.assertFalse(closedJson.get("open").getAsBoolean());
        Assertions.assertEquals("", closedJson.get("screenClass").getAsString());
        Assertions.assertEquals(-1, closedJson.get("containerId").getAsInt());
        Assertions.assertTrue(closedJson.getAsJsonArray("widgets").isEmpty());
        Assertions.assertTrue(closedJson.getAsJsonArray("slots").isEmpty());
        Assertions.assertEquals("SCREEN: CLOSED", UiIntrospector.formatSummary(closed, false));

        JsonObject carried = new JsonObject();
        carried.addProperty("empty", false);
        carried.addProperty("itemId", "minecraft:iron_ingot");
        carried.addProperty("count", 8);

        JsonObject widget = new JsonObject();
        widget.addProperty("index", 0);
        widget.addProperty("kind", "button");
        widget.addProperty("message", "Craft");
        widget.addProperty("x", 10);
        widget.addProperty("y", 20);
        widget.addProperty("width", 50);
        widget.addProperty("height", 20);
        widget.addProperty("active", true);
        widget.addProperty("visible", true);

        JsonObject slot = new JsonObject();
        slot.addProperty("index", 0);
        slot.addProperty("containerSection", "input");
        slot.addProperty("screenX", 100);
        slot.addProperty("screenY", 60);
        slot.addProperty("empty", false);
        slot.addProperty("itemId", "minecraft:iron_ore");
        slot.addProperty("count", 16);
        slot.addProperty("displayName", "Iron Ore");

        JsonObject extras = new JsonObject();
        extras.addProperty("energy", 5000);

        UiSnapshot open = new UiSnapshot(
                true,
                "net.minecraft.client.gui.screens.inventory.FurnaceScreen",
                "Furnace",
                854, 480,
                true, 3,
                "net.minecraft.world.inventory.FurnaceMenu",
                339, 157, 176, 166,
                carried,
                List.of(widget),
                List.of(slot),
                extras
        );

        JsonObject json = JsonParser.parseString(open.toJson().toString()).getAsJsonObject();
        Assertions.assertTrue(json.get("open").getAsBoolean());
        Assertions.assertEquals("Furnace", json.get("title").getAsString());
        Assertions.assertEquals(854, json.get("screenWidth").getAsInt());
        Assertions.assertEquals(480, json.get("screenHeight").getAsInt());
        Assertions.assertTrue(json.get("isContainer").getAsBoolean());
        Assertions.assertEquals(3, json.get("containerId").getAsInt());
        Assertions.assertEquals(339, json.get("guiLeft").getAsInt());
        Assertions.assertEquals(157, json.get("guiTop").getAsInt());
        Assertions.assertEquals(176, json.get("imageWidth").getAsInt());
        Assertions.assertEquals(166, json.get("imageHeight").getAsInt());
        Assertions.assertEquals("minecraft:iron_ingot", json.getAsJsonObject("carriedItem").get("itemId").getAsString());
        Assertions.assertEquals(1, json.getAsJsonArray("widgets").size());
        Assertions.assertEquals(1, json.getAsJsonArray("slots").size());
        Assertions.assertEquals(5000, json.getAsJsonObject("modExtras").get("energy").getAsInt());

        String summary = UiIntrospector.formatSummary(open, false);
        Assertions.assertTrue(summary.contains("FurnaceScreen"));
        Assertions.assertTrue(summary.contains("Craft"));
        Assertions.assertTrue(summary.contains("minecraft:iron_ore"));
    }

    // -------------------------------------------------------------------------
    // RaycastInspector.queryNbtPath dot/index extraction
    // -------------------------------------------------------------------------

    @Test
    void raycastQueryNbtPathDotBracketAndNegativeIndex() {
        CompoundTag root = new CompoundTag();
        CompoundTag energy = new CompoundTag();
        energy.putInt("stored", 42000);
        energy.putInt("capacity", 100000);
        root.put("Energy", energy);

        ListTag items = new ListTag();
        CompoundTag item0 = new CompoundTag();
        item0.putString("id", "minecraft:iron_ingot");
        item0.putInt("count", 16);
        CompoundTag item1 = new CompoundTag();
        item1.putString("id", "minecraft:gold_ingot");
        item1.putInt("count", 4);
        items.add(item0);
        items.add(item1);
        root.put("Items", items);

        CompoundTag dotted = new CompoundTag();
        dotted.putString("mode", "auto");
        root.put("custom.dotted:key", dotted);

        root.put("Bytes", new ByteArrayTag(new byte[]{10, 20, 30}));
        root.put("Ints", new IntArrayTag(new int[]{7, 8, 9}));
        root.put("Longs", new LongArrayTag(new long[]{100L, 200L}));

        Assertions.assertSame(root, RaycastInspector.queryNbtPath(root, ""));
        Assertions.assertSame(root, RaycastInspector.queryNbtPath(root, "$"));

        Tag stored = RaycastInspector.queryNbtPath(root, "Energy.stored");
        Assertions.assertInstanceOf(IntTag.class, stored);
        Assertions.assertEquals(42000, ((IntTag) stored).value());

        Tag itemId = RaycastInspector.queryNbtPath(root, "Items[0].id");
        Assertions.assertInstanceOf(StringTag.class, itemId);
        Assertions.assertEquals("minecraft:iron_ingot", ((StringTag) itemId).value());

        Tag lastId = RaycastInspector.queryNbtPath(root, "$.Items[-1].id");
        Assertions.assertInstanceOf(StringTag.class, lastId);
        Assertions.assertEquals("minecraft:gold_ingot", ((StringTag) lastId).value());

        Tag quoted = RaycastInspector.queryNbtPath(root, "[\"custom.dotted:key\"].mode");
        Assertions.assertInstanceOf(StringTag.class, quoted);
        Assertions.assertEquals("auto", ((StringTag) quoted).value());

        Assertions.assertEquals(20, RaycastInspector.tagToJson(RaycastInspector.queryNbtPath(root, "Bytes[1]")).getAsInt());
        Assertions.assertEquals(9, RaycastInspector.tagToJson(RaycastInspector.queryNbtPath(root, "Ints[-1]")).getAsInt());
        Assertions.assertEquals(200L, RaycastInspector.tagToJson(RaycastInspector.queryNbtPath(root, "Longs[1]")).getAsLong());

        // Misses, bounds & invalid syntax return null
        Assertions.assertNull(RaycastInspector.queryNbtPath(root, "Items[5].id"));
        Assertions.assertNull(RaycastInspector.queryNbtPath(root, "Energy.missing"));
        Assertions.assertNull(RaycastInspector.queryNbtPath(root, "Energy..stored"));
        Assertions.assertNull(RaycastInspector.queryNbtPath(root, "Energy."));
        Assertions.assertNull(RaycastInspector.queryNbtPath(root, "Items[]"));
        Assertions.assertNull(RaycastInspector.queryNbtPath(null, "Energy.stored"));
    }

    // -------------------------------------------------------------------------
    // Additional Thread 2 pure-logic smoke tests
    // -------------------------------------------------------------------------

    @Test
    void entityRadarVisionPanoramaUiControllerTelemetryAndModAdaptersHelpers() {
        // EntityRadar
        Assertions.assertEquals(0.0, EntityRadar.computeRelativeBearingDeg(0, 0, 0, 0, 10), EPS);
        Assertions.assertEquals(90.0, EntityRadar.computeRelativeBearingDeg(0, 0, 0, -10, 0), EPS);
        double eta = EntityRadar.computeProjectileEtaSeconds(10.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.5);
        Assertions.assertEquals(0.5, eta, EPS);
        Assertions.assertEquals(-1.0, EntityRadar.computeProjectileEtaSeconds(10.0, 0.0, 0.0, -1.0, 0.0, 0.0, 1.5), EPS);
        Assertions.assertEquals("valkyrienskies", EntityRadar.detectVehicleModHint("org.valkyrienskies.core.Ship"));
        Assertions.assertTrue(EntityRadar.computeThreatScore(false, true, false, -1, 2.0, true) >= 90.0);

        // VisionCaptureService & PanoramaScanner
        Assertions.assertEquals(2, VisionCaptureService.selectSafeDownscale(1920, 1080, 2, 0, 0));
        Assertions.assertEquals(1, VisionCaptureService.selectSafeDownscale(1921, 1080, 2, 0, 0));
        Assertions.assertArrayEquals(new int[]{640, 360}, VisionCaptureService.computeScaledDimensions(1920, 1080, 640, 640));
        JsonObject projected = VisionCaptureService.projectBoxToScreen(0, 0, 0, 0, 0, 70, 800, 600, -0.5, -0.5, 5.0, 0.5, 0.5, 6.0);
        Assertions.assertNotNull(projected);
        Assertions.assertTrue(projected.get("w").getAsInt() > 0);
        Assertions.assertNull(VisionCaptureService.projectBoxToScreen(0, 0, 0, 0, 0, 70, 800, 600, -0.5, -0.5, -6.0, 0.5, 0.5, -5.0));
        Assertions.assertEquals(8, PanoramaScanner.buildViewSchedule(0, 4, new double[]{-15, 15}).size());
        Assertions.assertEquals(-89.5, PanoramaScanner.clampPitch(-120.0), EPS);

        // UiController (SDL3 constants verified for MC 26.4)
        Assertions.assertEquals(InputConstants.MOUSE_BUTTON_LEFT, UiController.resolveMouseButton(0, null, "logical"));
        Assertions.assertEquals(InputConstants.MOUSE_BUTTON_RIGHT, UiController.resolveMouseButton(1, null, "logical"));
        Assertions.assertEquals(InputConstants.MOUSE_BUTTON_MIDDLE, UiController.resolveMouseButton(2, null, "logical"));
        Assertions.assertEquals(new UiController.SlotActionSpec(ContainerInput.QUICK_MOVE, 0),
                UiController.parseContainerInput("quick_move", -1));
        UiController.KeySpec esc = UiController.resolveKeySpec("Escape", "sdl");
        Assertions.assertNotNull(esc);
        Assertions.assertEquals(InputConstants.KEY_ESCAPE, esc.scancode());
        JsonObject modParams = new JsonObject();
        modParams.addProperty("shift", true);
        modParams.addProperty("ctrl", true);
        Assertions.assertEquals(InputConstants.MOD_SHIFT | InputConstants.MOD_CONTROL,
                UiController.parseModifiers(modParams, 0));

        // PlayerTelemetryCollector
        Assertions.assertEquals(20.0, PlayerTelemetryCollector.computeTps(25.0, 20.0), EPS);
        Assertions.assertEquals(10.0, PlayerTelemetryCollector.computeTps(100.0, 20.0), EPS);
        Assertions.assertTrue(PlayerTelemetryCollector.collectJvmPerf().get("heapMaxMb").getAsDouble() > 0.0);

        // ModUiAdapters pure soft-reflection smoke test
        ModUiAdapters adapters = new ModUiAdapters(MindContext.get());
        Object fakeMachine = new Object() {
            @SuppressWarnings("unused")
            final int energy = 7500;
            @SuppressWarnings("unused")
            final double badFloat = Double.NaN;
        };
        JsonObject extras = adapters.inspectObjects(null, null, fakeMachine);
        Assertions.assertTrue(extras.has("generic"));
        JsonObject fields = extras.getAsJsonObject("generic").getAsJsonObject("fields");
        Assertions.assertEquals(7500, fields.get("be.energy").getAsInt());
    }
}
