package com.oalgocraft.mind;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.FactoryCheckSpec;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.knowledge.MinecraftPlaybook;
import com.oalgocraft.mind.knowledge.PackKnowledgeReader;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.IngredientChoice;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeIndexSnapshot;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeOutput;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeSummary;
import com.oalgocraft.mind.knowledge.RecipeKnowledgeIndex.RecipeTreeNode;
import com.oalgocraft.mind.schematic.FactoryVerifier;
import com.oalgocraft.mind.schematic.NbtSchematicParser;
import com.oalgocraft.mind.schematic.SchematicData;
import com.oalgocraft.mind.schematic.SpongeLitematicParser;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import java.util.zip.GZIPOutputStream;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Thread 4 (t-knowledge) verification suite:
 * real 49-schematic NBT parsing & BOM, synthetic JSON/Sponge/Litematic parsing,
 * playbook.json coverage & lookup/search, strict ZERO-FAKE-PASS FactoryVerifier checks,
 * cycle-safe RecipeKnowledgeIndex tree resolver, and lenient JSON5/SNBT parsing.
 */
class SchematicKnowledgeTest {
    private static final Path SCHEMATICS_ROOT = locateSchematicsRoot();

    private static Path locateSchematicsRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cur != null; i++) {
            Path candidate = cur.resolve("schematics");
            if (Files.isDirectory(candidate.resolve("part1"))
                    && Files.isDirectory(candidate.resolve("part2"))) {
                return candidate;
            }
            cur = cur.getParent();
        }
        return Path.of("schematics").toAbsolutePath().normalize();
    }

    private static List<Path> listNbtFiles(Path dir) throws IOException {
        try (Stream<Path> s = Files.list(dir)) {
            return s.filter(p -> Files.isRegularFile(p)
                            && p.getFileName().toString().toLowerCase().endsWith(".nbt"))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .toList();
        }
    }

    // -------------------------------------------------------------------------
    // 1. ALL 48 public schematics (23 part1 + 25 part2)
    // -------------------------------------------------------------------------

    @Test
    void parsesAll23Part1AndAll25Part2RealNbtSchematicsWithBom() throws IOException {
        Path part1Dir = SCHEMATICS_ROOT.resolve("part1");
        Path part2Dir = SCHEMATICS_ROOT.resolve("part2");
        Assertions.assertTrue(Files.isDirectory(part1Dir), "Missing schematics/part1 directory");
        Assertions.assertTrue(Files.isDirectory(part2Dir), "Missing schematics/part2 directory");

        List<Path> part1Files = listNbtFiles(part1Dir);
        List<Path> part2Files = listNbtFiles(part2Dir);
        Assertions.assertEquals(23, part1Files.size(), "Expected exactly 23 .nbt files in schematics/part1");
        Assertions.assertEquals(25, part2Files.size(), "Expected exactly 25 .nbt files in schematics/part2");

        List<Path> all = new ArrayList<>(48);
        all.addAll(part1Files);
        all.addAll(part2Files);

        int parsedCount = 0;
        for (Path nbtPath : all) {
            String label = nbtPath.getParent().getFileName() + "/" + nbtPath.getFileName();
            SchematicSpec spec = SchematicData.parse(nbtPath);
            Assertions.assertNotNull(spec, label + " parsed to null");
            Assertions.assertEquals("nbt", spec.format(), label + " format");
            Assertions.assertTrue(spec.sizeX() > 0 && spec.sizeY() > 0 && spec.sizeZ() > 0,
                    label + " must have non-zero size, got " + spec.sizeX() + "x" + spec.sizeY() + "x" + spec.sizeZ());
            Assertions.assertFalse(spec.palette().isEmpty(), label + " palette must be non-empty");
            Assertions.assertFalse(spec.blocks().isEmpty(), label + " blocks must be non-empty");

            Map<String, Integer> bom = SchematicData.computeBom(spec);
            Assertions.assertFalse(bom.isEmpty(), label + " BOM must be non-empty");
            int bomSum = 0;
            int prevCount = Integer.MAX_VALUE;
            for (Map.Entry<String, Integer> e : bom.entrySet()) {
                Assertions.assertFalse(SchematicData.isAir(e.getKey()), label + " BOM leaked air: " + e.getKey());
                Assertions.assertFalse(e.getKey().contains("["), label + " BOM leaked properties: " + e.getKey());
                Assertions.assertTrue(e.getValue() > 0, label + " BOM count <= 0 for " + e.getKey());
                Assertions.assertTrue(e.getValue() <= prevCount, label + " BOM must be sorted descending");
                prevCount = e.getValue();
                bomSum += e.getValue();
            }
            Assertions.assertEquals(spec.blocks().size(), bomSum,
                    label + " BOM sum must equal non-air block count");

            JsonObject summary = spec.toJson(false);
            Assertions.assertEquals(spec.blocks().size(), summary.get("blockCount").getAsInt());
            parsedCount++;
        }
        Assertions.assertEquals(48, parsedCount);
    }

    @Test
    void loadsRealPart1AndPart2ManifestsWith48Factories() throws IOException {
        JsonObject manifest = FactoryVerifier.loadManifestFiles(
                SCHEMATICS_ROOT.resolve("manifest_part1.json"),
                SCHEMATICS_ROOT.resolve("manifest_part2.json"),
                true);
        Assertions.assertTrue(manifest.get("ok").getAsBoolean());
        Assertions.assertEquals(48, manifest.get("totalFactories").getAsInt());
        Assertions.assertEquals(23, manifest.get("part1Count").getAsInt());
        Assertions.assertEquals(25, manifest.get("part2Count").getAsInt());
        JsonObject proofCounts = manifest.getAsJsonObject("proofTypeCounts");
        for (String pt : List.of("kinetic", "multiblock", "me_online", "item_delta",
                "energy_delta", "fluid_delta", "pressure")) {
            Assertions.assertTrue(proofCounts.has(pt) && proofCounts.get(pt).getAsInt() > 0,
                    "Expected manifest proofType '" + pt + "' to appear at least once");
        }
    }

    // -------------------------------------------------------------------------
    // 2. Synthetic JSON, Sponge .schem (v2 + v3), and Litematica .litematic
    // -------------------------------------------------------------------------

    @Test
    void parsesSyntheticJsonBlueprintAndComputesBom(@TempDir Path tmp) throws IOException {
        String json = """
                {
                  "name": "mini_pump",
                  "size": [3, 2, 2],
                  "palette": [
                    "minecraft:air",
                    {"Name": "minecraft:stone", "Properties": {}},
                    {"Name": "minecraft:hopper", "Properties": {"facing": "east", "enabled": "true"}}
                  ],
                  "blocks": [
                    {"x": 0, "y": 0, "z": 0, "p": 0},
                    {"x": 0, "y": 0, "z": 0, "p": 1},
                    {"x": 1, "y": 0, "z": 0, "p": 1},
                    {"x": 2, "y": 1, "z": 1, "p": 2, "nbt": "{TransferCooldown:0}"}
                  ]
                }
                """;
        Path file = tmp.resolve("mini_pump.json");
        Files.writeString(file, json, StandardCharsets.UTF_8);

        SchematicSpec spec = SchematicData.parse(file);
        Assertions.assertEquals("json", spec.format());
        Assertions.assertEquals("mini_pump", spec.name());
        Assertions.assertEquals(3, spec.sizeX());
        Assertions.assertEquals(2, spec.sizeY());
        Assertions.assertEquals(2, spec.sizeZ());
        Assertions.assertEquals(3, spec.palette().size());
        Assertions.assertEquals(3, spec.blocks().size(), "air entry must be skipped from blocks");
        Assertions.assertEquals("{TransferCooldown:0}", spec.blockEntities().get("2,1,1"));

        Map<String, Integer> bom = SchematicData.computeBom(spec);
        Assertions.assertEquals(2, bom.get("minecraft:stone"));
        Assertions.assertEquals(1, bom.get("minecraft:hopper"));
        Assertions.assertFalse(bom.containsKey("minecraft:air"));

        // Verify listAvailable skips manifest_*.json
        Files.writeString(tmp.resolve("manifest_part99.json"), "{}", StandardCharsets.UTF_8);
        List<Path> avail = SchematicData.listAvailable(tmp);
        Assertions.assertEquals(1, avail.size());
        Assertions.assertEquals("mini_pump.json", avail.get(0).getFileName().toString());
    }

    @Test
    void parsesSyntheticSpongeV2AndV3SchemFiles(@TempDir Path tmp) throws IOException {
        // Build Sponge v2: 2x1x2 (index order y,z,x): [air(0), stone(1), chest(130 varint!), air(0)]
        byte[] v2Bytes = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "Version", 2);
            writeShortTag(dos, "Width", (short) 2);
            writeShortTag(dos, "Height", (short) 1);
            writeShortTag(dos, "Length", (short) 2);
            // Palette compound with sparse ID including multi-byte varint 130 (0x82, 0x01)
            writeTagHeader(dos, 10, "Palette");
            writeIntTag(dos, "minecraft:air", 0);
            writeIntTag(dos, "minecraft:stone", 1);
            writeIntTag(dos, "minecraft:chest[facing=north]", 130);
            dos.writeByte(0);
            // BlockData: [0, 1, 0x82, 0x01, 0]
            writeByteArrayTag(dos, "BlockData", new byte[]{0, 1, (byte) 0x82, 0x01, 0});
            // BlockEntities list with one chest at [0,0,1]
            writeTagHeader(dos, 9, "BlockEntities");
            dos.writeByte(10);
            dos.writeInt(1);
            writeStringTag(dos, "Id", "minecraft:chest");
            writeIntArrayTag(dos, "Pos", new int[]{0, 0, 1});
            dos.writeByte(0);
            dos.writeByte(0); // end root
        });
        Path v2Path = tmp.resolve("test_v2.schem");
        Files.write(v2Path, v2Bytes);

        SchematicSpec v2 = SchematicData.parse(v2Path);
        Assertions.assertEquals("schem", v2.format());
        Assertions.assertEquals(2, v2.sizeX());
        Assertions.assertEquals(1, v2.sizeY());
        Assertions.assertEquals(2, v2.sizeZ());
        Assertions.assertEquals(2, v2.blocks().size());
        Assertions.assertTrue(v2.blockEntities().containsKey("0,0,1"));
        Map<String, Integer> v2Bom = SchematicData.computeBom(v2);
        Assertions.assertEquals(1, v2Bom.get("minecraft:stone"));
        Assertions.assertEquals(1, v2Bom.get("minecraft:chest"));

        // Build Sponge v3: wrapped under "Schematic" with Blocks.{Palette, Data, BlockEntities}
        byte[] v3Bytes = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeTagHeader(dos, 10, "Schematic");
            writeIntTag(dos, "Version", 3);
            writeShortTag(dos, "Width", (short) 2);
            writeShortTag(dos, "Height", (short) 1);
            writeShortTag(dos, "Length", (short) 1);
            writeTagHeader(dos, 10, "Blocks");
            writeTagHeader(dos, 10, "Palette");
            writeIntTag(dos, "minecraft:air", 0);
            writeIntTag(dos, "create:shaft[axis=x]", 1);
            dos.writeByte(0);
            writeByteArrayTag(dos, "Data", new byte[]{0, 1});
            writeTagHeader(dos, 9, "BlockEntities");
            dos.writeByte(10);
            dos.writeInt(1);
            writeStringTag(dos, "Id", "create:shaft");
            writeIntArrayTag(dos, "Pos", new int[]{1, 0, 0});
            writeTagHeader(dos, 10, "Data");
            writeFloatTag(dos, "Speed", 64.0f);
            dos.writeByte(0);
            dos.writeByte(0);
            dos.writeByte(0); // end Blocks
            dos.writeByte(0); // end Schematic
            dos.writeByte(0); // end root
        });
        Path v3Path = tmp.resolve("test_v3.schem");
        Files.write(v3Path, v3Bytes);

        SchematicSpec v3 = SpongeLitematicParser.parseSponge(v3Path);
        Assertions.assertEquals(3, v3.metadata().get("spongeVersion").getAsInt());
        Assertions.assertEquals(1, v3.blocks().size());
        Assertions.assertEquals("create:shaft", SchematicData.computeBom(v3).keySet().iterator().next());
        Assertions.assertTrue(v3.blockEntities().get("1,0,0").contains("64.0f"));
    }

    @Test
    void parsesSyntheticLitematicWithNegativeSize(@TempDir Path tmp) throws IOException {
        // 2x1x2 region, Size = (-2, 1, 2), Position = (1, 0, 0) -> covers x in [0,1], y=0, z in [0,1]
        // 2-bit palette: [air(0), iron_block(1)] -> indices [1, 0, 0, 1] -> long = 0b01_00_00_01 = 65L
        byte[] bytes = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "Version", 6);
            writeTagHeader(dos, 10, "Regions");
            writeTagHeader(dos, 10, "Main");
            writeTagHeader(dos, 10, "Position");
            writeIntTag(dos, "x", 1);
            writeIntTag(dos, "y", 0);
            writeIntTag(dos, "z", 0);
            dos.writeByte(0);
            writeTagHeader(dos, 10, "Size");
            writeIntTag(dos, "x", -2);
            writeIntTag(dos, "y", 1);
            writeIntTag(dos, "z", 2);
            dos.writeByte(0);
            writeTagHeader(dos, 9, "BlockStatePalette");
            dos.writeByte(10);
            dos.writeInt(2);
            writeStringTag(dos, "Name", "minecraft:air");
            dos.writeByte(0);
            writeStringTag(dos, "Name", "minecraft:iron_block");
            dos.writeByte(0);
            writeLongArrayTag(dos, "BlockStates", new long[]{65L});
            dos.writeByte(0); // end Main
            dos.writeByte(0); // end Regions
            dos.writeByte(0); // end root
        });
        Path path = tmp.resolve("neg_region.litematic");
        Files.write(path, bytes);

        SchematicSpec spec = SchematicData.parse(path);
        Assertions.assertEquals("litematic", spec.format());
        Assertions.assertEquals(2, spec.sizeX());
        Assertions.assertEquals(1, spec.sizeY());
        Assertions.assertEquals(2, spec.sizeZ());
        Assertions.assertEquals(2, spec.blocks().size());
        Assertions.assertEquals(2, SchematicData.computeBom(spec).get("minecraft:iron_block"));
    }

    @Test
    void nbtParserRoundTripsCompoundTagSnbt() {
        NbtSchematicParser.CompoundTag tag = new NbtSchematicParser.CompoundTag(Map.of(
                "create:speed", new NbtSchematicParser.FloatTag(32.0f),
                "formed", new NbtSchematicParser.ByteTag((byte) 1)
        ));
        String snbt = tag.toSnbt();
        Assertions.assertTrue(snbt.contains("\"create:speed\":32.0f"));
        Assertions.assertTrue(snbt.contains("formed:1b"));
    }

    // -------------------------------------------------------------------------
    // 3. Playbook JSON coverage & lookup/search
    // -------------------------------------------------------------------------

    @Test
    void playbookCoversAllVanillaAnd14DistrictModTopics() {
        JsonObject root = MinecraftPlaybook.loadPlaybook();
        Assertions.assertTrue(root.has("vanilla") && root.get("vanilla").isJsonObject());
        Assertions.assertTrue(root.has("districts") && root.get("districts").isJsonObject());
        Assertions.assertTrue(root.has("mods") && root.get("mods").isJsonObject());

        JsonObject vanilla = root.getAsJsonObject("vanilla");
        for (String sec : List.of(
                "survival_priorities", "progression", "mining", "food_hunger_healing",
                "combat", "enchanting", "nether_end", "villagers", "redstone")) {
            Assertions.assertTrue(vanilla.has(sec), "Missing vanilla section: " + sec);
        }

        JsonObject districts = root.getAsJsonObject("districts");
        for (int i = 1; i <= 14; i++) {
            String key = "D" + i;
            Assertions.assertTrue(districts.has(key), "Missing district: " + key);
        }

        Set<String> requiredMods = Set.of(
                "create", "mekanism", "ae2", "refinedstorage",
                "immersiveengineering", "industrialforegoing", "oritech",
                "enderio", "powah", "pneumaticcraft", "bigreactors",
                "sfm", "fluxnetworks", "pipez", "xnet", "modularrouters",
                "ironfurnaces", "botanypots", "mysticalagriculture",
                "productivebees", "compactmachines",
                "computercraft", "rftoolsutility",
                "draconicevolution", "avaritia", "tconstruct",
                "tacz", "pointblank", "jeg", "ntgl",
                "vs2", "eureka", "immersive_vehicles",
                "nourished", "ftbquests", "jei", "oalgocraft"
        );
        JsonObject mods = root.getAsJsonObject("mods");
        for (String mod : requiredMods) {
            Assertions.assertTrue(mods.has(mod), "Missing required mod topic in playbook.json: " + mod);
        }

        // Verify addon nesting / lookup / aliases / search
        Assertions.assertTrue(MinecraftPlaybook.lookupTopic("oritech").get("found").getAsBoolean());
        Assertions.assertTrue(MinecraftPlaybook.lookupTopic("createaddition").get("found").getAsBoolean());
        Assertions.assertTrue(MinecraftPlaybook.lookupTopic("D7").get("found").getAsBoolean());
        Assertions.assertFalse(MinecraftPlaybook.lookupTopic("nonexistent_xyz_topic").get("ok").getAsBoolean());

        JsonObject search = MinecraftPlaybook.search("multiblock assembly click", 5);
        Assertions.assertTrue(search.get("total").getAsInt() > 0);
        Assertions.assertTrue(MinecraftPlaybook.listTopics("all").get("total").getAsInt() >= 60);
    }

    // -------------------------------------------------------------------------
    // 4. FactoryVerifier strict ZERO-FAKE-PASS proof evaluation
    // -------------------------------------------------------------------------

    @Test
    void factoryVerifierStrictlyEnforcesAllProofTypes() {
        // kinetic
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "kinetic", obj("{\"Speed\":0.0}"), obj("{\"Speed\":0.0}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "kinetic", obj("{}"), obj("{\"Speed\":0.005}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "kinetic", obj("{}"), obj("{\"Speed\":\"NaN\"}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "kinetic", obj("{\"Speed\":0.0}"), obj("{\"Speed\":64.0}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "kinetic", obj("{}"), obj("{\"Speed\":-16.0}"), "", "", "increase")));

        // multiblock
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{\"formed\":0}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{\"ie_mb\":{}}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{\"assembled\":\"1b\"}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{\"ie_mb\":{\"pos\":[0,0,0]}}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "multiblock", obj("{}"), obj("{\"blockId\":\"bigreactors:basic_reactorcontroller\",\"properties\":{\"assembled\":\"true\"}}"),
                "", "", "increase")));

        // me_online
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "me_online", obj("{}"), obj("{\"storedPower\":0,\"online\":false}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "me_online", obj("{}"), obj("{\"storedPower\":5000,\"properties\":{\"state\":\"offline\"}}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "me_online", obj("{}"), obj("{\"ae2\":{\"storedPower\":1600.0}}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "me_online", obj("{}"), obj("{\"blockId\":\"ae2:controller\",\"properties\":{\"state\":\"online\"}}"), "", "", "increase")));

        // item_delta (unchanged rejected, positive accepted, transmuted item accepted, drain accepted, missing drain rejected)
        JsonObject oneIron = obj("{\"nbt\":{\"Items\":[{\"id\":\"minecraft:iron_ingot\",\"count\":4}]}}");
        JsonObject oneIronAndSheet = obj("{\"nbt\":{\"Items\":[{\"id\":\"minecraft:iron_ingot\",\"count\":3},{\"id\":\"create:iron_sheet\",\"count\":1}]}}");
        JsonObject twoIron = obj("{\"nbt\":{\"Items\":[{\"id\":\"minecraft:iron_ingot\",\"count\":2}]}}");
        JsonObject emptyInv = obj("{\"nbt\":{\"Items\":[]}}");

        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, oneIron, "Items", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, oneIronAndSheet, "Items", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, oneIronAndSheet, "Items", "create:iron_sheet", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, oneIronAndSheet, "Items", "minecraft:diamond", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, twoIron, "Items", "", "drain")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, emptyInv, "Items", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("item_delta", oneIron, obj("{}"), "Items", "", "drain")));

        // energy_delta (unchanged rejected, positive accepted, drain accepted, opt-in equilibrated disabled by default)
        JsonObject e100 = obj("{\"nbt\":{\"Energy\":1000}}");
        JsonObject e100Same = obj("{\"nbt\":{\"Energy\":1000}}");
        JsonObject e250 = obj("{\"nbt\":{\"Energy\":2500}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("energy_delta", e100, e100Same, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("energy_delta", e100, e250, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("energy_delta", e250, e100, "", "", "drain")));
        // Cross-source guard: NBT before must NOT compare against Transfer API after
        JsonObject capEnergy = obj("{\"capabilities\":{\"energy\":{\"amount\":5000,\"capacity\":10000}}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("energy_delta", e100, capEnergy, "", "", "increase")));
        // Opt-in equilibrated mode
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("energy_delta", e100, e100Same, "", "", "increase", "", 500.0)));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("energy_delta", e100, e100Same, "", "", "increase", "", 0.0)));

        // fluid_delta
        JsonObject f500 = obj("{\"capabilities\":{\"fluids\":{\"totalMb\":500,\"amounts\":{\"minecraft:water\":500}}}}");
        JsonObject f500Same = obj("{\"capabilities\":{\"fluids\":{\"totalMb\":500,\"amounts\":{\"minecraft:water\":500}}}}");
        JsonObject f1500 = obj("{\"capabilities\":{\"fluids\":{\"totalMb\":1500,\"amounts\":{\"minecraft:water\":1500}}}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("fluid_delta", f500, f500Same, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("fluid_delta", f500, f1500, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("fluid_delta", f1500, f500, "", "minecraft:water", "drain")));

        // pressure (must be > 0 AND strictly increasing)
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("pressure", obj("{\"air\":-500}"), obj("{\"air\":0}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("pressure", obj("{\"air\":1000}"), obj("{\"air\":1000}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("pressure", obj("{\"air\":2000}"), obj("{\"air\":1000}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("pressure", obj("{\"air\":0}"), obj("{\"air\":1500}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("pressure", obj("{\"pressure\":1.2}"), obj("{\"pressure\":2.5}"), "", "", "increase")));

        // block_exists & FactoryCheckSpec overload
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("block_exists", null, obj("{\"blockId\":\"minecraft:air\"}"), "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                new FactoryCheckSpec("Press check", 0, 0, 0, "block_exists", "", "create:mechanical_press", "increase", ""),
                null,
                obj("{\"blockId\":\"create:mechanical_press\"}"))));

        // Invalid proof type and invalid direction rejected
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("unknown_type", obj("{}"), obj("{\"x\":1}"), "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("item_delta", e100, e250, "", "", "sideways")));
    }

    // -------------------------------------------------------------------------
    // 5. RecipeKnowledgeIndex cycle-safe recipe tree resolver
    // -------------------------------------------------------------------------

    @Test
    void recipeTreeResolverHandlesMultiStepDiamondAndCyclesSafely() {
        // Multi-step: log -> 4 planks -> 4 sticks (from 2 planks) -> iron_pickaxe (3 iron_ingot + 2 sticks)
        RecipeSummary planks = RecipeSummary.ofSimple("r_planks", "minecraft:crafting", "minecraft:oak_planks", 4,
                List.of("minecraft:oak_log"));
        RecipeSummary sticks = RecipeSummary.ofSimple("r_sticks", "minecraft:crafting", "minecraft:stick", 4,
                List.of("minecraft:oak_planks", "minecraft:oak_planks"));
        RecipeSummary pick = RecipeSummary.ofSimple("r_pick", "minecraft:crafting", "minecraft:iron_pickaxe", 1,
                List.of("minecraft:iron_ingot", "minecraft:iron_ingot", "minecraft:iron_ingot",
                        "minecraft:stick", "minecraft:stick"));

        RecipeIndexSnapshot snap = RecipeKnowledgeIndex.buildIndexes(List.of(planks, sticks, pick));
        Assertions.assertEquals(1, snap.byOutput().get("minecraft:iron_pickaxe").size());
        Assertions.assertEquals(1, snap.byIngredient().get("minecraft:oak_planks").size());
        Assertions.assertEquals(3, snap.byType().get("minecraft:crafting").count());

        RecipeTreeNode pickTree = RecipeKnowledgeIndex.buildRecipeTree("iron_pickaxe", 1, snap.byOutput(), 5);
        Assertions.assertFalse(RecipeKnowledgeIndex.containsCycle(pickTree));
        Map<String, Integer> raw = RecipeKnowledgeIndex.collectRawMaterials(pickTree);
        Assertions.assertEquals(3, raw.get("minecraft:iron_ingot"));
        Assertions.assertEquals(1, raw.get("minecraft:oak_log"));

        // Depth limit stops expansion cleanly
        RecipeTreeNode shallow = RecipeKnowledgeIndex.buildRecipeTree("minecraft:iron_pickaxe", 1, snap.byOutput(), 1);
        Assertions.assertTrue(shallow.children().stream().anyMatch(RecipeTreeNode::depthLimited));

        // Mutual cycle: iron_ingot <-> iron_block (must terminate and flag cycle!)
        RecipeSummary ingotToBlock = RecipeSummary.ofSimple("r_block", "minecraft:crafting", "minecraft:iron_block", 1,
                List.of("minecraft:iron_ingot", "minecraft:iron_ingot", "minecraft:iron_ingot",
                        "minecraft:iron_ingot", "minecraft:iron_ingot", "minecraft:iron_ingot",
                        "minecraft:iron_ingot", "minecraft:iron_ingot", "minecraft:iron_ingot"));
        RecipeSummary blockToIngot = RecipeSummary.ofSimple("r_ingot", "minecraft:crafting", "minecraft:iron_ingot", 9,
                List.of("minecraft:iron_block"));
        RecipeIndexSnapshot cyclic = RecipeKnowledgeIndex.buildIndexes(List.of(ingotToBlock, blockToIngot));

        RecipeTreeNode cycleTree = RecipeKnowledgeIndex.buildRecipeTree("minecraft:iron_block", 1, cyclic.byOutput(), 6);
        Assertions.assertTrue(RecipeKnowledgeIndex.containsCycle(cycleTree), "Mutual cycle must be detected");

        // Self-cycle: foo -> foo
        RecipeSummary selfLoop = RecipeSummary.ofSimple("r_self", "test:loop", "mod:foo", 1, List.of("mod:foo"));
        RecipeIndexSnapshot selfSnap = RecipeKnowledgeIndex.buildIndexes(List.of(selfLoop));
        RecipeTreeNode selfTree = RecipeKnowledgeIndex.buildRecipeTree("mod:foo", 1, selfSnap.byOutput(), 4);
        Assertions.assertTrue(RecipeKnowledgeIndex.containsCycle(selfTree), "Self-cycle must be detected");

        // Diamond DAG (NOT a cycle!): A -> B + C, B -> D, C -> D
        RecipeSummary rA = new RecipeSummary("r_a", "minecraft:crafting", "synthetic", "", 0, 0, 0, 0f,
                List.of(new RecipeOutput("mod:a", 1)),
                List.of(IngredientChoice.ofItem("mod:b"), IngredientChoice.ofItem("mod:c")), List.of());
        RecipeSummary rB = RecipeSummary.ofSimple("r_b", "minecraft:crafting", "mod:b", 1, List.of("mod:d"));
        RecipeSummary rC = RecipeSummary.ofSimple("r_c", "minecraft:crafting", "mod:c", 1, List.of("mod:d"));
        RecipeIndexSnapshot diamond = RecipeKnowledgeIndex.buildIndexes(List.of(rA, rB, rC));
        RecipeTreeNode diamondTree = RecipeKnowledgeIndex.buildRecipeTree("mod:a", 1, diamond.byOutput(), 5);
        Assertions.assertFalse(RecipeKnowledgeIndex.containsCycle(diamondTree), "Diamond DAG must NOT be flagged as cycle");
        Assertions.assertEquals(2, RecipeKnowledgeIndex.collectRawMaterials(diamondTree).get("mod:d"));
    }

    // -------------------------------------------------------------------------
    // 6. PackKnowledgeReader lenient JSON5/SNBT parser
    // -------------------------------------------------------------------------

    @Test
    void packKnowledgeReaderParsesLenientJson5AndSnbt() {
        String snbt = """
                {
                  // comment
                  title: 'Test Chapter',
                  order_index: 3,
                  flags: [I; 1, 2, 3],
                  amount: 100L,
                  ratio: 0.5f,
                  enabled: 1b,
                  trailing: [
                    { id: "minecraft:stone", count: 4 },
                  ],
                }
                """;
        JsonObject parsed = PackKnowledgeReader.parseJson5OrSnbt(snbt).getAsJsonObject();
        Assertions.assertEquals("Test Chapter", parsed.get("title").getAsString());
        Assertions.assertEquals(3, parsed.get("order_index").getAsInt());
        JsonArray flags = parsed.getAsJsonArray("flags");
        Assertions.assertEquals(3, flags.size());
        Assertions.assertEquals(1, flags.get(0).getAsInt());
        Assertions.assertEquals(100, parsed.get("amount").getAsInt());
        Assertions.assertEquals(1, parsed.getAsJsonArray("trailing").size());
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static boolean passed(JsonObject verdict) {
        return verdict.has("passed") && verdict.get("passed").getAsBoolean();
    }

    private static JsonObject obj(String json) {
        return com.google.gson.JsonParser.parseString(json).getAsJsonObject();
    }

    @FunctionalInterface
    private interface NbtWriter {
        void write(DataOutputStream dos) throws IOException;
    }

    private static byte[] gzipNbt(NbtWriter writer) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        try (GZIPOutputStream gz = new GZIPOutputStream(baos);
             DataOutputStream dos = new DataOutputStream(gz)) {
            writer.write(dos);
        }
        return baos.toByteArray();
    }

    private static void writeTagHeader(DataOutputStream dos, int type, String name) throws IOException {
        dos.writeByte(type);
        dos.writeUTF(name);
    }

    private static void writeShortTag(DataOutputStream dos, String name, short v) throws IOException {
        writeTagHeader(dos, 2, name);
        dos.writeShort(v);
    }

    private static void writeIntTag(DataOutputStream dos, String name, int v) throws IOException {
        writeTagHeader(dos, 3, name);
        dos.writeInt(v);
    }

    private static void writeFloatTag(DataOutputStream dos, String name, float v) throws IOException {
        writeTagHeader(dos, 5, name);
        dos.writeFloat(v);
    }

    private static void writeStringTag(DataOutputStream dos, String name, String v) throws IOException {
        writeTagHeader(dos, 8, name);
        dos.writeUTF(v);
    }

    private static void writeByteArrayTag(DataOutputStream dos, String name, byte[] arr) throws IOException {
        writeTagHeader(dos, 7, name);
        dos.writeInt(arr.length);
        dos.write(arr);
    }

    private static void writeIntArrayTag(DataOutputStream dos, String name, int[] arr) throws IOException {
        writeTagHeader(dos, 11, name);
        dos.writeInt(arr.length);
        for (int v : arr) dos.writeInt(v);
    }

    private static void writeLongArrayTag(DataOutputStream dos, String name, long[] arr) throws IOException {
        writeTagHeader(dos, 12, name);
        dos.writeInt(arr.length);
        for (long v : arr) dos.writeLong(v);
    }
}
