package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.SpatialSnapshot;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.BlockCategory;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.BuildPad;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.GroupedIngredient;
import com.oalgocraft.mind.companion.ai.CompanionWorldQuery.OutputItem;
import com.oalgocraft.mind.companion.debug.WorldInspector;
import com.oalgocraft.mind.perception.PanoramaScanner;
import com.oalgocraft.mind.perception.SpatialGridScanner;
import java.awt.image.BufferedImage;
import java.io.InputStream;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Verification &amp; allocation-budget tests for Wave 14 spatial scanner optimizations across
 * {@link SpatialSnapshot}, {@link SpatialGridScanner}, {@link PanoramaScanner},
 * {@link CompanionWorldQuery}, and {@link WorldInspector}.
 */
class SpatialScannerOptTest {

    private static final String[] EXPECTED_FLAG_NAMES = {
            "SOLID", "WALKABLE", "CLIMBABLE", "WATER", "LAVA", "FIRE",
            "VOID_DROP", "FALLING_OVERHEAD", "MACHINE", "CONTAINER", "ORE", "CROP", "DOOR"
    };

    private static final Set<String> REF_MACHINE_KEYWORDS = Set.of(
            "machine", "furnace", "smelter", "crusher", "macerator", "pulverizer",
            "assembler", "foundry", "compressor", "centrifuge", "extractor",
            "generator", "reactor", "turbine", "boiler", "dynamo", "solar",
            "energizer", "enrichment", "infuser", "refinery", "condenser",
            "press", "mixer", "drill", "harvester", "planter", "pump",
            "miner", "quarry", "alloy_smelter", "sag_mill", "sagmill", "conduit",
            "pipe", "cable", "controller", "interface", "terminal", "drive",
            "charger", "inscriber", "electrolyzer", "distillery", "distiller", "oven",
            "kiln", "burner", "engine", "motor", "gearbox", "crafter",
            "router", "laser", "beacon", "enchanting_table", "brewing_stand"
    );

    private static final Set<String> REF_CONTAINER_KEYWORDS = Set.of(
            "chest", "barrel", "shulker_box", "hopper", "crate", "drawer",
            "storage_box", "cabinet", "locker", "bin", "vault", "silo",
            "depot", "dispenser", "dropper", "strongbox", "toolbox"
    );

    private static final Set<String> REF_DECOR_BE_KEYWORDS = Set.of(
            "sign", "banner", "skull", "head", "flower_pot", "decorated_pot",
            "bed", "bell", "campfire", "jukebox", "lectern", "conduit_frame",
            "hanging_sign", "painting", "brushable"
    );

    private static final Set<String> REF_WORKSTATION_KEYWORDS = Set.of(
            "crafting_table", "furnace", "blast_furnace", "smoker", "anvil",
            "smithing_table", "enchanting_table", "grindstone", "stonecutter",
            "loom", "cartography_table", "brewing_stand", "fletching_table",
            "lectern", "composter", "cauldron", "beacon", "workbench",
            "assembler", "part_builder", "tool_station", "tinker_station",
            "inscriber", "pattern_encoding_terminal", "arcane_workbench"
    );

    @Test
    void intrinsicFlagClassifierMatchesReferenceAcrossCorpusAndEdgeCases() {
        String[] corpus = {
                null, "", "   ", ":", "minecraft:", "air", "minecraft:air", "minecraft:cave_air",
                "minecraft:void_air", "oalgomind:unloaded", "MINECRAFT:AIR",
                "minecraft:stone", "minecraft:water", "minecraft:flowing_water", "minecraft:bubble_column",
                "minecraft:lava", "minecraft:flowing_lava", "minecraft:fire", "minecraft:soul_fire",
                "minecraft:ladder", "mod:iron_ladder", "minecraft:vine", "minecraft:weeping_vines",
                "minecraft:weeping_vines_plant", "minecraft:twisting_vines", "minecraft:twisting_vines_plant",
                "minecraft:cave_vines", "minecraft:cave_vines_plant", "minecraft:scaffolding",
                "minecraft:iron_ore", "minecraft:deepslate_diamond_ore", "minecraft:ancient_debris",
                "mod:raw_ancient_debris_block", "minecraft:oak_door", "mod:door", "minecraft:iron_trapdoor",
                "mod:trapdoor", "minecraft:oak_fence_gate", "mod:fence_gate",
                "minecraft:wheat", "minecraft:carrots", "minecraft:potatoes", "minecraft:beetroots",
                "minecraft:nether_wart", "minecraft:torchflower_crop", "minecraft:pitcher_crop",
                "minecraft:cocoa", "mod:rice_crop", "mod:magic_crops",
                "minecraft:pumpkin", "minecraft:stone_pressure_plate", "minecraft:chest", "minecraft:barrel",
                "minecraft:white_shulker_box", "mod:big_storage_box_mk2", "create:item_vault",
                "create:mechanical_press", "enderio:alloy_smelter", "enderio:sag_mill", "enderio:sagmill",
                "mekanism:enrichment_chamber", "mekanism:fission_reactor_casing", "ae2:me_drive",
                "ae2:pattern_encoding_terminal", "ae2:inscriber", "tconstruct:part_builder",
                "tconstruct:tool_station", "tconstruct:tinker_station", "ars:arcane_workbench",
                "minecraft:crafting_table", "minecraft:furnace", "minecraft:blast_furnace",
                "minecraft:enchanting_table", "minecraft:brewing_stand", "minecraft:lectern",
                "minecraft:oak_sign", "minecraft:oak_hanging_sign", "minecraft:flower_pot",
                "minecraft:decorated_pot", "minecraft:campfire", "minecraft:soul_campfire",
                "mod:furnace_sign", "mod:alloy__smelter", "mod:_chest", "mod:chest_",
                "minecraft:magma_block", "minecraft:cactus", "minecraft:powder_snow",
                "minecraft:wither_rose", "minecraft:sweet_berry_bush", "minecraft:pointed_dripstone",
                "minecraft:sand", "minecraft:red_sand", "minecraft:gravel",
                "minecraft:blue_concrete_powder", "minecraft:anvil", "minecraft:chipped_anvil",
                "minecraft:damaged_anvil", "minecraft:dragon_egg", "minecraft:suspicious_sand",
                "minecraft:suspicious_gravel", "CREATE:MECHANICAL_PRESS", "Minecraft:Blast_Furnace",
                "mod:super_pattern_encoding_terminal_v2", "mod:my_conduit_frame_decor",
                "plain_furnace", "plain_sand", "plain_lava"
        };

        for (String id : corpus) {
            Assertions.assertEquals(refClassifyIntrinsicFlags(id), SpatialGridScanner.classifyIntrinsicFlags(id),
                    "classifyIntrinsicFlags mismatch for: " + id);
            Assertions.assertEquals(refIsHazard(id), SpatialGridScanner.isHazardBlockId(id),
                    "isHazardBlockId mismatch for: " + id);
            Assertions.assertEquals(refIsFalling(id), SpatialGridScanner.isFallingBlockId(id),
                    "isFallingBlockId mismatch for: " + id);
            Assertions.assertEquals(refIsWorkstation(id), SpatialGridScanner.isWorkstationId(id),
                    "isWorkstationId mismatch for: " + id);
        }
    }

    @Test
    void flagNamesLookupTableMatchesAll8192BitmasksAndMasksHighBits() {
        for (int mask = 0; mask <= SpatialSnapshot.ALL_FLAGS_MASK; mask++) {
            JsonArray arr = SpatialGridScanner.flagNames(mask);
            Assertions.assertEquals(Integer.bitCount(mask), arr.size(), "Size mismatch for mask=" + mask);
            int idx = 0;
            for (int bit = 0; bit < EXPECTED_FLAG_NAMES.length; bit++) {
                if ((mask & (1 << bit)) != 0) {
                    Assertions.assertEquals(EXPECTED_FLAG_NAMES[bit], arr.get(idx++).getAsString(),
                            "Name mismatch at mask=" + mask + " bit=" + bit);
                }
            }
        }
        // High bits above bit 12 must be ignored cleanly and hit the same cached entry.
        JsonArray base = SpatialGridScanner.flagNames(SpatialSnapshot.FLAG_SOLID | SpatialSnapshot.FLAG_ORE);
        JsonArray withHigh = SpatialGridScanner.flagNames(
                SpatialSnapshot.FLAG_SOLID | SpatialSnapshot.FLAG_ORE | 0xFFFF0000);
        Assertions.assertSame(base, withHigh);
    }

    @Test
    void spatialSnapshotToJsonAndStreamingJsonStringAreIdentical() {
        List<String> palette = List.of(
                "minecraft:air",
                "minecraft:stone",
                "mod:quoted\"block\\name\n\t\u0007",
                "create:mechanical_press"
        );
        int[] indices = {0, 1, 2, 3, 9000, -1};
        int[] flags = {0, SpatialSnapshot.FLAG_SOLID, SpatialSnapshot.ALL_FLAGS_MASK, 1 << 14, -7, 257};
        byte[] blockLight = {0, 7, 15, (byte) 255, 12, 3};
        byte[] skyLight = {15, 0, 8, (byte) 200, 1, 14};
        List<String> hazards = List.of("lava: 3 voxels (nearest 2.5m at -10,60,4)", "quote:\"test\"");

        SpatialSnapshot snap = new SpatialSnapshot(-128, 64, -99999, 1, 0, 1,
                palette, indices, flags, blockLight, skyLight, hazards);

        JsonObject dom = snap.toJson();
        String streamed = snap.toJsonString();
        JsonObject parsedStream = JsonParser.parseString(streamed).getAsJsonObject();
        Assertions.assertEquals(dom, parsedStream);

        // Null / empty fields safety.
        SpatialSnapshot empty = new SpatialSnapshot(0, 0, 0, 0, 0, 0, null, null, null, null, null, null);
        Assertions.assertEquals(empty.toJson(), JsonParser.parseString(empty.toJsonString()).getAsJsonObject());
    }

    @Test
    void allocationBudgetsCutByOver85PercentVsWave6Baseline() {
        java.lang.management.ThreadMXBean raw = ManagementFactory.getThreadMXBean();
        if (!(raw instanceof com.sun.management.ThreadMXBean sun) || !sun.isThreadAllocatedMemorySupported()) {
            return;
        }
        try {
            if (!sun.isThreadAllocatedMemoryEnabled()) {
                sun.setThreadAllocatedMemoryEnabled(true);
            }
        } catch (Throwable ignored) {
            return;
        }

        // 1. SpatialSnapshot.toJson() 25x17x25 (Wave 6 baseline: 1,362,408 B; >85% cut => <= 204,361 B)
        int rx = 12, ry = 8, rz = 12;
        int sx = rx * 2 + 1, sy = ry * 2 + 1, sz = rz * 2 + 1;
        int vox = sx * sy * sz;
        List<String> palette = List.of(
                "minecraft:air", "minecraft:stone", "minecraft:grass_block", "minecraft:oak_planks",
                "minecraft:diamond_ore", "create:mechanical_press", "minecraft:chest", "minecraft:water"
        );
        int[] indices = new int[vox];
        int[] flags = new int[vox];
        byte[] blockLight = new byte[vox];
        byte[] skyLight = new byte[vox];
        for (int ly = 0; ly < sy; ly++) {
            for (int lz = 0; lz < sz; lz++) {
                for (int lx = 0; lx < sx; lx++) {
                    int idx = SpatialGridScanner.indexOf(lx, ly, lz, sx, sy, sz);
                    int p = ly < 6 ? 1 : (ly == 6 ? 2 : ((lx + lz) % 19 == 0 ? 5 : 0));
                    indices[idx] = p;
                    flags[idx] = p == 0 ? 0 : (SpatialSnapshot.FLAG_SOLID | (p == 5 ? SpatialSnapshot.FLAG_MACHINE : 0));
                    blockLight[idx] = (byte) ((lx + ly) & 15);
                    skyLight[idx] = (byte) (ly >= 7 ? 15 : 0);
                }
            }
        }
        SpatialSnapshot snap = new SpatialSnapshot(0, 64, 0, rx, ry, rz, palette, indices, flags, blockLight, skyLight,
                List.of("lava: 2 voxels (nearest 5.0m at 5,60,0)"));

        // Warmup
        long sink = 0;
        for (int i = 0; i < 40; i++) {
            sink += snap.toJson().getAsJsonArray("indices").size();
        }
        long b0 = sun.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 20; i++) {
            sink += snap.toJson().getAsJsonArray("indices").size();
        }
        long snapBytesPerOp = (sun.getCurrentThreadAllocatedBytes() - b0) / 20;
        Assertions.assertTrue(snapBytesPerOp < 200_000L,
                "Expected SpatialSnapshot.toJson() < 200 KB (>85% cut vs 1,362 KB baseline), got " + snapBytesPerOp + " B");

        // 2. flagNames 1k (Wave 6 baseline: 200,630 B => 0 B after warmup)
        for (int m = 0; m <= SpatialSnapshot.ALL_FLAGS_MASK; m++) {
            sink += SpatialGridScanner.flagNames(m).size();
        }
        long f0 = sun.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 1000; i++) {
            sink += SpatialGridScanner.flagNames((i * 73) & SpatialSnapshot.ALL_FLAGS_MASK).size();
        }
        long flagBytes = sun.getCurrentThreadAllocatedBytes() - f0;
        Assertions.assertTrue(flagBytes < 1024L,
                "Expected warmed flagNames(1k) near 0 B (baseline 200.6 KB), got " + flagBytes + " B");

        // 3. classifyIntrinsicFlags 1k (Wave 6 baseline: 243,050 B => 0 B after warmup)
        String[] sampleIds = {
                "minecraft:stone", "minecraft:diamond_ore", "create:mechanical_press",
                "minecraft:chest", "minecraft:lava", "minecraft:gravel", "minecraft:crafting_table"
        };
        for (String id : sampleIds) {
            sink += SpatialGridScanner.classifyIntrinsicFlags(id);
        }
        long c0 = sun.getCurrentThreadAllocatedBytes();
        for (int i = 0; i < 1000; i++) {
            String id = sampleIds[i % sampleIds.length];
            sink += SpatialGridScanner.classifyIntrinsicFlags(id);
            if (SpatialGridScanner.isHazardBlockId(id)) sink += 3;
            if (SpatialGridScanner.isFallingBlockId(id)) sink += 5;
            if (SpatialGridScanner.isWorkstationId(id)) sink += 7;
        }
        long classifyBytes = sun.getCurrentThreadAllocatedBytes() - c0;
        Assertions.assertTrue(classifyBytes < 1024L,
                "Expected warmed classifyIntrinsicFlags(1k) near 0 B (baseline 243 KB), got " + classifyBytes + " B");
        Assertions.assertTrue(sink != Long.MIN_VALUE);
    }

    @Test
    void findFlatBuildPadsPrefixSumMatchesBruteForceReference() {
        Random rng = new Random(20270102L);
        int w = 17;
        int d = 17;
        int[][] groundY = new int[w][d];
        boolean[][] dry = new boolean[w][d];
        int[][] foliage = new int[w][d];
        boolean[][] headroom = new boolean[w][d];

        for (int x = 0; x < w; x++) {
            for (int z = 0; z < d; z++) {
                groundY[x][z] = 64 + (rng.nextInt(5) == 0 ? 1 : 0);
                dry[x][z] = rng.nextInt(12) != 0;
                headroom[x][z] = rng.nextInt(12) != 0;
                foliage[x][z] = rng.nextInt(3);
            }
        }
        // Carve a guaranteed perfectly flat 5x5 pad and a 1-step uneven 5x5 pad with 80% maxY.
        for (int x = 2; x < 7; x++) {
            for (int z = 2; z < 7; z++) {
                groundY[x][z] = 65;
                dry[x][z] = true;
                headroom[x][z] = true;
                foliage[x][z] = (x + z) % 2;
            }
        }
        for (int x = 10; x < 15; x++) {
            for (int z = 10; z < 15; z++) {
                groundY[x][z] = (x == 10 && z < 14) ? 64 : 65;
                dry[x][z] = true;
                headroom[x][z] = true;
                foliage[x][z] = 0;
            }
        }

        List<BuildPad> pads = CompanionWorldQuery.findFlatBuildPads(
                groundY, dry, foliage, headroom, 100, 200, 108, 65, 208, List.of(3, 5, 7), 3);
        Assertions.assertFalse(pads.isEmpty());
        for (BuildPad pad : pads) {
            int gx0 = pad.originX() - 100;
            int gz0 = pad.originZ() - 200;
            int minY = Integer.MAX_VALUE;
            int maxY = Integer.MIN_VALUE;
            int folSum = 0;
            for (int ix = 0; ix < pad.size(); ix++) {
                for (int iz = 0; iz < pad.size(); iz++) {
                    Assertions.assertTrue(dry[gx0 + ix][gz0 + iz]);
                    Assertions.assertTrue(headroom[gx0 + ix][gz0 + iz]);
                    int y = groundY[gx0 + ix][gz0 + iz];
                    minY = Math.min(minY, y);
                    maxY = Math.max(maxY, y);
                    folSum += foliage[gx0 + ix][gz0 + iz];
                }
            }
            Assertions.assertTrue(maxY - minY <= 1);
            Assertions.assertEquals(maxY, pad.originY());
            Assertions.assertEquals(folSum, pad.foliageToClear());
            Assertions.assertTrue(pad.flatnessScore() >= 0.75);
        }
    }

    @Test
    void companionWorldQueryColorTerminalCategorizerAndRecipeMatchEdgeCases() {
        // Case-insensitive & whitespace-trimmed color/terminal/category checks.
        Assertions.assertEquals("rosa/ciliegio",
                CompanionWorldQuery.describeBlockColorIt("  Minecraft:Cherry_Leaves ", 0));
        Assertions.assertEquals("viola/lavanda",
                CompanionWorldQuery.describeBlockColorIt("BIOMESOPLENTY:JACARANDA_LEAVES", 0x8F63C4));
        Assertions.assertEquals("marrone",
                CompanionWorldQuery.describeBlockColorIt("minecraft:oak_planks", 0));

        Assertions.assertTrue(CompanionWorldQuery.isStorageTerminalBlockId(" AE2:Crafting_Terminal "));
        Assertions.assertTrue(CompanionWorldQuery.isStorageTerminalBlockId("CREATE:ITEM_VAULT"));
        Assertions.assertFalse(CompanionWorldQuery.isStorageTerminalBlockId("minecraft:dirt"));

        Assertions.assertEquals(BlockCategory.CRAFTING_TABLE,
                CompanionWorldQuery.categorizeBlockId("minecraft:crafting_table", false, false, false));
        Assertions.assertEquals(BlockCategory.CHEST,
                CompanionWorldQuery.categorizeBlockId("minecraft:oak_barrel", false, false, false));
        Assertions.assertEquals(BlockCategory.WORKSTATION,
                CompanionWorldQuery.categorizeBlockId("create:mechanical_press", false, false, false));
        Assertions.assertEquals(BlockCategory.ORE,
                CompanionWorldQuery.categorizeBlockId("mod:mythril", false, true, false));
        Assertions.assertEquals(BlockCategory.TREE,
                CompanionWorldQuery.categorizeBlockId("mod:bark_trunk", true, false, false));

        int exactOut = CompanionWorldQuery.matchesRecipeQuery(
                "minecraft:iron_pickaxe",
                List.of(new OutputItem("MINECRAFT:IRON_PICKAXE", 1)),
                List.of(new GroupedIngredient("minecraft:iron_ingot", 3, "", List.of("minecraft:iron_ingot"))),
                "iron_pickaxe",
                "output");
        Assertions.assertEquals(100, exactOut);
        int pathOnlyOut = CompanionWorldQuery.matchesRecipeQuery(
                "custom:pick_recipe",
                List.of(new OutputItem("CUSTOM:IRON_PICKAXE", 1)),
                List.of(new GroupedIngredient("minecraft:iron_ingot", 3, "", List.of("minecraft:iron_ingot"))),
                "iron_pickaxe",
                "output");
        Assertions.assertEquals(95, pathOnlyOut);
        int partialOut = CompanionWorldQuery.matchesRecipeQuery(
                "custom:pick_head_recipe",
                List.of(new OutputItem("custom:iron_pickaxe_head", 1)),
                List.of(),
                "iron_pickaxe",
                "output");
        Assertions.assertEquals(60, partialOut);
    }

    @Test
    void panoramaScannerPitchesContactSheetAndWorldInspectorHotspots() {
        JsonObject params = new JsonObject();
        JsonArray pitches = new JsonArray();
        pitches.add(-30.0);
        pitches.add(0.0);
        pitches.add(120.0);
        pitches.add("not_a_number");
        params.add("pitches", pitches);
        PanoramaScanner.Config cfg = PanoramaScanner.Config.fromJson(params);
        Assertions.assertArrayEquals(new double[]{-30.0, 0.0, 89.5}, cfg.pitches(), 1e-6);

        Assertions.assertEquals(45.0, PanoramaScanner.wrapYaw(45.0), 1e-6);
        Assertions.assertEquals(-170.0, PanoramaScanner.wrapYaw(190.0), 1e-6);
        Assertions.assertEquals(170.0, PanoramaScanner.wrapYaw(-190.0), 1e-6);

        BufferedImage t1 = new BufferedImage(32, 24, BufferedImage.TYPE_INT_RGB);
        BufferedImage t2 = new BufferedImage(32, 24, BufferedImage.TYPE_INT_RGB);
        BufferedImage sheet = PanoramaScanner.buildContactSheet(
                List.of(new PanoramaScanner.TileInput(t1, "#0 y0 p0 stone 4m"),
                        new PanoramaScanner.TileInput(t2, "#1 y90 p0 MISS")),
                2);
        Assertions.assertEquals(64, sheet.getWidth());
        Assertions.assertEquals(24, sheet.getHeight());

        JsonArray hotspots = WorldInspector.findMobHotspots(
                Map.of("minecraft:zombie", 60, "minecraft:skeleton", 25, "minecraft:creeper", 25, "minecraft:cow", 10),
                25);
        Assertions.assertEquals(3, hotspots.size());
        Assertions.assertEquals("minecraft:zombie", hotspots.get(0).getAsJsonObject().get("type").getAsString());
        Assertions.assertEquals("HIGH", hotspots.get(0).getAsJsonObject().get("severity").getAsString());
        Assertions.assertEquals("minecraft:creeper", hotspots.get(1).getAsJsonObject().get("type").getAsString());
        Assertions.assertEquals("WARN", hotspots.get(1).getAsJsonObject().get("severity").getAsString());
        Assertions.assertEquals("minecraft:skeleton", hotspots.get(2).getAsJsonObject().get("type").getAsString());
    }

    @Test
    void zeroClientOrFbxBytecodeLeaksInServerSpatialClasses() throws Exception {
        Class<?>[] serverClasses = {
                SpatialSnapshot.class,
                CompanionWorldQuery.class,
                WorldInspector.class
        };
        for (Class<?> cls : serverClasses) {
            String path = "/" + cls.getName().replace('.', '/') + ".class";
            byte[] bytes;
            try (InputStream is = cls.getResourceAsStream(path)) {
                Assertions.assertNotNull(is, "Missing class bytes for " + cls.getName());
                bytes = is.readAllBytes();
            }
            String raw = new String(bytes, StandardCharsets.ISO_8859_1);
            Assertions.assertFalse(raw.contains("net/minecraft/client"),
                    "Client bytecode ref leaked into server class " + cls.getName());
            Assertions.assertFalse(raw.contains("dev/fbxskins"),
                    "fbxskins bytecode ref leaked into server class " + cls.getName());
        }
    }

    // -------------------------------------------------------------------------
    // Independent reference implementations mirroring pre-optimization logic
    // -------------------------------------------------------------------------

    private static int refClassifyIntrinsicFlags(String blockId) {
        if (blockId == null || blockId.isBlank()) return 0;
        String norm = blockId.toLowerCase(Locale.ROOT);
        int colon = norm.indexOf(':');
        String path = colon >= 0 ? norm.substring(colon + 1) : norm;
        if ("air".equals(path) || "cave_air".equals(path) || "void_air".equals(path) || "unloaded".equals(path)) {
            return 0;
        }
        int flags = 0;
        if (path.equals("water") || path.equals("flowing_water") || path.equals("bubble_column")) {
            flags |= SpatialSnapshot.FLAG_WATER;
        }
        if (path.equals("lava") || path.equals("flowing_lava")) {
            flags |= SpatialSnapshot.FLAG_LAVA;
        }
        if (path.equals("fire") || path.equals("soul_fire")) {
            flags |= SpatialSnapshot.FLAG_FIRE;
        }
        if (path.equals("ladder") || path.endsWith("_ladder")
                || path.equals("vine") || path.equals("weeping_vines") || path.equals("weeping_vines_plant")
                || path.equals("twisting_vines") || path.equals("twisting_vines_plant")
                || path.equals("cave_vines") || path.equals("cave_vines_plant")
                || path.equals("scaffolding")) {
            flags |= SpatialSnapshot.FLAG_CLIMBABLE;
        }
        if (path.contains("_ore") || path.equals("ancient_debris") || path.contains("ancient_debris")) {
            flags |= SpatialSnapshot.FLAG_ORE;
        }
        if (path.endsWith("_door") || path.equals("door")
                || path.endsWith("_trapdoor") || path.equals("trapdoor")
                || path.endsWith("_fence_gate") || path.equals("fence_gate")) {
            flags |= SpatialSnapshot.FLAG_DOOR;
        }
        if (path.equals("wheat") || path.equals("carrots") || path.equals("potatoes")
                || path.equals("beetroots") || path.equals("nether_wart")
                || path.equals("torchflower_crop") || path.equals("pitcher_crop")
                || path.equals("cocoa") || path.endsWith("_crop") || path.endsWith("_crops")) {
            flags |= SpatialSnapshot.FLAG_CROP;
        }
        if (refContainsAny(path, REF_CONTAINER_KEYWORDS)) {
            flags |= SpatialSnapshot.FLAG_CONTAINER;
        }
        if (!refContainsAny(path, REF_DECOR_BE_KEYWORDS) && refContainsAny(path, REF_MACHINE_KEYWORDS)) {
            flags |= SpatialSnapshot.FLAG_MACHINE;
        }
        return flags;
    }

    private static boolean refIsHazard(String blockId) {
        if (blockId == null || blockId.isBlank()) return false;
        String lower = blockId.toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.equals("lava") || path.equals("flowing_lava")
                || path.equals("fire") || path.equals("soul_fire")
                || path.equals("magma_block") || path.equals("cactus")
                || path.equals("powder_snow") || path.equals("wither_rose")
                || path.equals("sweet_berry_bush") || path.equals("pointed_dripstone")
                || path.equals("campfire") || path.equals("soul_campfire");
    }

    private static boolean refIsFalling(String blockId) {
        if (blockId == null || blockId.isBlank()) return false;
        String lower = blockId.toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return path.equals("sand") || path.equals("red_sand") || path.equals("gravel")
                || path.endsWith("_concrete_powder") || path.equals("anvil")
                || path.equals("chipped_anvil") || path.equals("damaged_anvil")
                || path.equals("dragon_egg") || path.equals("suspicious_sand")
                || path.equals("suspicious_gravel");
    }

    private static boolean refIsWorkstation(String blockId) {
        if (blockId == null || blockId.isBlank()) return false;
        String lower = blockId.toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;
        return refContainsAny(path, REF_WORKSTATION_KEYWORDS);
    }

    private static boolean refContainsAny(String path, Set<String> needles) {
        for (String keyword : needles) {
            int from = 0;
            int kLen = keyword.length();
            int pLen = path.length();
            while (from <= pLen - kLen) {
                int idx = path.indexOf(keyword, from);
                if (idx < 0) break;
                boolean leftOk = (idx == 0) || path.charAt(idx - 1) == '_';
                int end = idx + kLen;
                boolean rightOk = (end == pLen) || path.charAt(end) == '_';
                if (leftOk && rightOk) return true;
                from = idx + 1;
            }
        }
        return false;
    }
}
