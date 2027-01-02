package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.schematic.FactoryVerifier;
import com.oalgocraft.mind.schematic.FactoryVerifier.CompactSchematicGrid;
import com.oalgocraft.mind.schematic.FactoryVerifier.SchematicVerificationResult;
import com.oalgocraft.mind.schematic.NbtSchematicParser;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompactBlockList;
import com.oalgocraft.mind.schematic.NbtSchematicParser.CompoundTag;
import com.oalgocraft.mind.schematic.SchematicData;
import com.oalgocraft.mind.schematic.SpongeLitematicParser;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import java.util.zip.GZIPOutputStream;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Wave 16 Track 5 verification &amp; performance suite for {@link NbtSchematicParser},
 * {@link SpongeLitematicParser}, and {@link FactoryVerifier}.
 *
 * <p>Verifies zero behavioral/format regressions across all 48 real {@code .nbt} schematics,
 * synthetic {@code .nbt}, {@code .schem} (v2/v3), {@code .litematic} (2..12-bit packed), and
 * {@code .json} schematics, strict ZERO-FAKE-PASS {@link FactoryVerifier} proofs, and RAM/speedup
 * budgets for compact palette-indexed primitive storage &amp; verification.
 */
class SchematicParsersAndVerifierOptTest {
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
    // 1. Exact bit-for-bit parity on ALL 48 real .nbt schematics
    // -------------------------------------------------------------------------

    @Test
    void streamingNbtParserMatchesDomParseCompoundOnAll48RealSchematics() throws IOException {
        List<Path> all = new ArrayList<>(48);
        all.addAll(listNbtFiles(SCHEMATICS_ROOT.resolve("part1")));
        all.addAll(listNbtFiles(SCHEMATICS_ROOT.resolve("part2")));
        Assertions.assertEquals(48, all.size());

        for (Path nbtPath : all) {
            String label = nbtPath.getParent().getFileName() + "/" + nbtPath.getFileName();
            SchematicSpec streamed = NbtSchematicParser.parse(nbtPath);
            CompoundTag domRoot = NbtSchematicParser.readNbtFile(nbtPath);
            SchematicSpec viaDom = NbtSchematicParser.parseCompound(
                    domRoot,
                    SchematicData.baseName(nbtPath),
                    nbtPath.toAbsolutePath().normalize().toString());

            Assertions.assertEquals(viaDom.name(), streamed.name(), label + " name");
            Assertions.assertEquals(viaDom.path(), streamed.path(), label + " path");
            Assertions.assertEquals(viaDom.format(), streamed.format(), label + " format");
            Assertions.assertEquals(viaDom.sizeX(), streamed.sizeX(), label + " sizeX");
            Assertions.assertEquals(viaDom.sizeY(), streamed.sizeY(), label + " sizeY");
            Assertions.assertEquals(viaDom.sizeZ(), streamed.sizeZ(), label + " sizeZ");
            Assertions.assertEquals(viaDom.palette(), streamed.palette(), label + " palette");
            Assertions.assertEquals(viaDom.blocks(), streamed.blocks(), label + " blocks");
            Assertions.assertEquals(viaDom.blockEntities(), streamed.blockEntities(), label + " blockEntities");
            Assertions.assertEquals(viaDom.metadata(), streamed.metadata(), label + " metadata");

            Assertions.assertInstanceOf(CompactBlockList.class, streamed.blocks(), label + " compact blocks");
            CompactBlockList compact = (CompactBlockList) streamed.blocks();
            Assertions.assertEquals(4, compact.storageBytesPerBlock(), label + " should use 4B PACKED_INT mode");

            // Primitive palette histogram matches BOM block sum
            int[] hist = compact.paletteHistogram(streamed.palette().size());
            int histSum = 0;
            for (int c : hist) histSum += c;
            Assertions.assertEquals(compact.size(), histSum, label + " histogram sum");

            // CompactSchematicGrid round-trip & 100% self-verification
            CompactSchematicGrid grid = FactoryVerifier.buildCompactGrid(streamed);
            Assertions.assertTrue(grid.isDense(), label + " grid should be dense");
            Assertions.assertEquals(1, grid.storageBytesPerVoxel(), label + " grid should use 1B/voxel");
            SchematicVerificationResult selfCheck = FactoryVerifier.verifySchematicPlacement(
                    streamed, 100, -60, 200,
                    (wx, wy, wz) -> grid.blockStateAt(wx - 100, wy + 60, wz - 200),
                    true, 8);
            Assertions.assertTrue(selfCheck.passed(), label + " self-verify must pass");
            Assertions.assertEquals(streamed.blocks().size(), selfCheck.matched(), label + " matched count");
        }
    }

    // -------------------------------------------------------------------------
    // 2. NBT streaming edge cases: blocks-before-palette, palettes, UTF-8, modes
    // -------------------------------------------------------------------------

    @Test
    void nbtStreamingHandlesBlocksBeforePaletteMultiPaletteAndUtf8(@TempDir Path tmp) throws IOException {
        // Construct uncompressed NBT where "blocks" appears BEFORE "palette", plus non-ASCII UTF-8 & entities.
        byte[] rawNbt = rawNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "DataVersion", 4325);
            writeIntTag(dos, "Railways_DataVersion", 2);
            writeStringTag(dos, "author", "Åzy_日本語_✓");

            // "blocks" written BEFORE "palette"!
            writeTagHeader(dos, 9, "blocks");
            dos.writeByte(10);
            dos.writeInt(5);

            // Block 0: air at (0,0,0) with BE nbt (must be skipped including its BE!)
            writeIntListTag(dos, "pos", 0, 0, 0);
            writeIntTag(dos, "state", 0);
            writeTagHeader(dos, 10, "nbt");
            writeStringTag(dos, "id", "ignored:air_be");
            dos.writeByte(0);
            dos.writeByte(0);

            // Block 1: invalid state -1 (must be skipped)
            writeIntListTag(dos, "pos", 1, 0, 0);
            writeIntTag(dos, "state", -1);
            dos.writeByte(0);

            // Block 2: out-of-range state 99 (must be skipped)
            writeIntListTag(dos, "pos", 9, 9, 9);
            writeIntTag(dos, "state", 99);
            dos.writeByte(0);

            // Block 3: valid hopper at (2,1,3) with UTF-8 BE nbt
            writeIntListTag(dos, "pos", 2, 1, 3);
            writeIntTag(dos, "state", 1);
            writeTagHeader(dos, 10, "nbt");
            writeStringTag(dos, "CustomName", "L'Entonnoir \"★\"\nTab\t\\End");
            writeIntArrayTag(dos, "Arr", new int[]{10, -20, 30});
            writeLongArrayTag(dos, "Longs", new long[]{1L, -999_999_999_999L});
            dos.writeByte(0);
            dos.writeByte(0);

            // Block 4: valid stone at (5,0,2) — also tests inferred size (6x2x4) since "size" is omitted!
            writeIntListTag(dos, "pos", 5, 0, 2);
            writeIntTag(dos, "state", 2);
            dos.writeByte(0);

            // "entities" list (2 dummy entities — skipped in-stream without DOM materialization)
            writeTagHeader(dos, 9, "entities");
            dos.writeByte(10);
            dos.writeInt(2);
            writeStringTag(dos, "id", "minecraft:armor_stand");
            dos.writeByte(0);
            writeStringTag(dos, "id", "minecraft:item_frame");
            dos.writeByte(0);

            // "palettes" (2 palettes) followed by overriding "palette"
            writeTagHeader(dos, 9, "palettes");
            dos.writeByte(9);
            dos.writeInt(2);
            // palette 0 in palettes
            dos.writeByte(10);
            dos.writeInt(1);
            writeStringTag(dos, "Name", "minecraft:dirt");
            dos.writeByte(0);
            // palette 1 in palettes
            dos.writeByte(10);
            dos.writeInt(1);
            writeStringTag(dos, "Name", "minecraft:sand");
            dos.writeByte(0);

            // Direct "palette" overrides "palettes"
            writeTagHeader(dos, 9, "palette");
            dos.writeByte(10);
            dos.writeInt(3);
            writeStringTag(dos, "Name", "minecraft:air");
            dos.writeByte(0);
            writeStringTag(dos, "Name", "minecraft:hopper");
            writeTagHeader(dos, 10, "Properties");
            writeStringTag(dos, "facing", "north");
            writeStringTag(dos, "enabled", "true");
            dos.writeByte(0);
            dos.writeByte(0);
            writeStringTag(dos, "Name", "minecraft:stone");
            dos.writeByte(0);

            dos.writeByte(0); // end root
        });

        Path file = tmp.resolve("blocks_before_palette.nbt");
        Files.write(file, rawNbt);

        SchematicSpec streamed = NbtSchematicParser.parse(file);
        SchematicSpec viaDom = NbtSchematicParser.parseCompound(
                NbtSchematicParser.readNbtBytes(rawNbt),
                "blocks_before_palette",
                file.toAbsolutePath().normalize().toString());

        Assertions.assertEquals(viaDom.sizeX(), streamed.sizeX());
        Assertions.assertEquals(viaDom.sizeY(), streamed.sizeY());
        Assertions.assertEquals(viaDom.sizeZ(), streamed.sizeZ());
        Assertions.assertEquals(6, streamed.sizeX());
        Assertions.assertEquals(2, streamed.sizeY());
        Assertions.assertEquals(4, streamed.sizeZ());
        Assertions.assertEquals(viaDom.palette(), streamed.palette());
        Assertions.assertEquals(viaDom.blocks(), streamed.blocks());
        Assertions.assertEquals(viaDom.blockEntities(), streamed.blockEntities());
        Assertions.assertEquals(viaDom.metadata(), streamed.metadata());

        Assertions.assertEquals(2, streamed.blocks().size());
        Assertions.assertEquals("minecraft:hopper[enabled=true,facing=north]", streamed.palette().get(1));
        Assertions.assertEquals("Åzy_日本語_✓", streamed.metadata().get("author").getAsString());
        Assertions.assertEquals(2, streamed.metadata().get("entityCount").getAsInt());
        Assertions.assertEquals(1, streamed.metadata().get("skippedAirBlocks").getAsInt());
        Assertions.assertTrue(streamed.metadata().get("createSchematic").getAsBoolean());
        Assertions.assertFalse(streamed.blockEntities().containsKey("0,0,0"));
        Assertions.assertTrue(streamed.blockEntities().get("2,1,3").contains("L'Entonnoir \\\"★\\\"\\nTab\\t\\\\End"));
    }

    @Test
    void compactBlockListPromotesCleanlyAcrossAll3ModesAndEnforcesImmutability() throws IOException {
        // Mode 2 (PACKED_LONG, 8 B/block): coordinates outside 0..255 (negative and >255) and palette > 255
        StringBuilder json = new StringBuilder("{\"size\":[400,20,400],\"palette\":[");
        for (int i = 0; i < 300; i++) {
            if (i > 0) json.append(',');
            json.append("\"mod:block_").append(i).append('"');
        }
        json.append("],\"blocks\":[");
        json.append("[0,0,0,1],");          // starts in PACKED_INT
        json.append("[-50,10,300,299]");    // promotes to PACKED_LONG
        json.append("]}");

        SchematicSpec longSpec = SpongeLitematicParser.parseJsonString(json.toString(), "long_mode", "");
        CompactBlockList longList = (CompactBlockList) longSpec.blocks();
        Assertions.assertEquals(8, longList.storageBytesPerBlock());
        Assertions.assertEquals(new BlockEntry(0, 0, 0, 1), longList.get(0));
        Assertions.assertEquals(new BlockEntry(-50, 10, 300, 299), longList.get(1));
        Assertions.assertEquals(List.of(new BlockEntry(0, 0, 0, 1), new BlockEntry(-50, 10, 300, 299)), longList);
        Assertions.assertThrows(UnsupportedOperationException.class, () -> longList.add(new BlockEntry(1, 1, 1, 1)));

        // Mode 3 (WIDE_INT, 16 B/block): extreme coordinates > 32767
        String wideJson = """
                {
                  "size": [10, 10, 10],
                  "palette": ["minecraft:stone", "minecraft:glass"],
                  "blocks": [
                    [0, 0, 0, 0],
                    [500, -200, 100, 1],
                    [-50000, 40000, 100000, 1]
                  ]
                }
                """;
        SchematicSpec wideSpec = SpongeLitematicParser.parseJsonString(wideJson, "wide_mode", "");
        CompactBlockList wideList = (CompactBlockList) wideSpec.blocks();
        Assertions.assertEquals(16, wideList.storageBytesPerBlock());
        Assertions.assertEquals(new BlockEntry(-50000, 40000, 100000, 1), wideList.get(2));
        Assertions.assertArrayEquals(new int[]{1, 2}, wideList.paletteHistogram(2));

        // Sparse grid fallback for out-of-bounds/negative coords
        CompactSchematicGrid sparseGrid = FactoryVerifier.buildCompactGrid(wideSpec);
        Assertions.assertFalse(sparseGrid.isDense());
        Assertions.assertEquals("minecraft:stone", sparseGrid.blockStateAt(0, 0, 0));
        Assertions.assertEquals("minecraft:glass", sparseGrid.blockStateAt(-50000, 40000, 100000));
        Assertions.assertEquals("minecraft:air", sparseGrid.blockStateAt(1, 2, 3));
        Assertions.assertArrayEquals(new int[]{1, 2}, sparseGrid.computePaletteCounts());

        // Truncated header & non-compound errors
        Assertions.assertThrows(EOFException.class, () -> NbtSchematicParser.readNbtBytes(new byte[]{10}));
        Assertions.assertThrows(IOException.class, () -> NbtSchematicParser.readNbtBytes(new byte[]{1, 0, 0}));
    }

    // -------------------------------------------------------------------------
    // 3. Sponge .schem (sparse >65536 IDs, multi-byte varints, error guards)
    // -------------------------------------------------------------------------

    @Test
    void spongeHandlesSparseHighPaletteIdsAndRejectsTruncatedOrOverflowVarints() throws IOException {
        // Raw palette IDs: air=0, stone=70000 (3-byte varint -> triggers PrimitiveIntMap fallback!), unknown=999
        byte[] data = encodeVarints(0, 70_000, 999, 70_000);
        byte[] bytes = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "Version", 2);
            writeShortTag(dos, "Width", (short) 2);
            writeShortTag(dos, "Height", (short) 1);
            writeShortTag(dos, "Length", (short) 2);
            writeTagHeader(dos, 10, "Palette");
            writeIntTag(dos, "minecraft:air", 0);
            writeIntTag(dos, "minecraft:stone", 70_000);
            dos.writeByte(0);
            writeByteArrayTag(dos, "BlockData", data);
            dos.writeByte(0);
        });
        CompoundTag root = NbtSchematicParser.readNbtBytes(bytes);
        SchematicSpec spec = SpongeLitematicParser.parseSpongeCompound(root, "sparse_sponge", "");
        Assertions.assertEquals(2, spec.blocks().size());
        Assertions.assertEquals(1, spec.metadata().get("skippedAirBlocks").getAsInt());
        Assertions.assertEquals(4, spec.metadata().get("decodedBlocks").getAsLong());
        Assertions.assertEquals(new BlockEntry(1, 0, 0, 1), spec.blocks().get(0));
        Assertions.assertEquals(new BlockEntry(1, 0, 1, 1), spec.blocks().get(1));

        // Truncated varint (MSB set on final byte) must throw IOException
        byte[] trunc = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeShortTag(dos, "Width", (short) 1);
            writeShortTag(dos, "Height", (short) 1);
            writeShortTag(dos, "Length", (short) 1);
            writeTagHeader(dos, 10, "Palette");
            writeIntTag(dos, "minecraft:stone", 1);
            dos.writeByte(0);
            writeByteArrayTag(dos, "BlockData", new byte[]{(byte) 0x80});
            dos.writeByte(0);
        });
        Assertions.assertThrows(IOException.class,
                () -> SpongeLitematicParser.parseSpongeCompound(NbtSchematicParser.readNbtBytes(trunc), "t", ""));

        // Overflow varint (6 continuation bytes) must throw IOException
        byte[] overflow = gzipNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeShortTag(dos, "Width", (short) 1);
            writeShortTag(dos, "Height", (short) 1);
            writeShortTag(dos, "Length", (short) 1);
            writeTagHeader(dos, 10, "Palette");
            writeIntTag(dos, "minecraft:stone", 1);
            dos.writeByte(0);
            writeByteArrayTag(dos, "BlockData", new byte[]{(byte) 0x81, (byte) 0x81, (byte) 0x81, (byte) 0x81, (byte) 0x81, (byte) 0x81, 0});
            dos.writeByte(0);
        });
        Assertions.assertThrows(IOException.class,
                () -> SpongeLitematicParser.parseSpongeCompound(NbtSchematicParser.readNbtBytes(overflow), "o", ""));
    }

    // -------------------------------------------------------------------------
    // 4. Litematica bit-widths (2..12 bits, zero-word air skip vs non-air index 0)
    // -------------------------------------------------------------------------

    @Test
    void litematicDecodesAllBitWidthsIncludingUnalignedWordCrossingsAndNonAirIndexZero() throws IOException {
        // Test palette sizes covering bits = 2, 3, 4, 5, 6, 8, 9 (both power-of-two and non-power-of-two!)
        int[] paletteSizes = {2, 5, 16, 20, 40, 200, 300};
        for (boolean indexZeroIsAir : new boolean[]{true, false}) {
            for (int palSize : paletteSizes) {
                int sx = 35; // > 32 so 2-bit/4-bit/8-bit zero-word skip triggers inside rows!
                int sy = 2;
                int sz = 3;
                int total = sx * sy * sz;
                int bits = Math.max(2, 32 - Integer.numberOfLeadingZeros(Math.max(1, palSize - 1)));
                int[] expectedLocal = new int[total];
                // Leave row (y=0, z=0) all zeros to exercise zero-word fast skip (when indexZeroIsAir)
                // AND verify non-air index 0 is NEVER skipped when !indexZeroIsAir!
                for (int i = sx; i < total; i++) {
                    expectedLocal[i] = (i % 7 == 0) ? 0 : (1 + (i * 13) % (palSize - 1));
                }
                long[] packed = packLitematicBits(expectedLocal, bits);

                byte[] bytes = rawNbt(dos -> {
                    writeTagHeader(dos, 10, "");
                    writeIntTag(dos, "Version", 6);
                    writeTagHeader(dos, 10, "Regions");
                    writeTagHeader(dos, 10, "R0");
                    writeTagHeader(dos, 10, "Position");
                    writeIntTag(dos, "x", 0);
                    writeIntTag(dos, "y", 0);
                    writeIntTag(dos, "z", 0);
                    dos.writeByte(0);
                    writeTagHeader(dos, 10, "Size");
                    writeIntTag(dos, "x", sx);
                    writeIntTag(dos, "y", sy);
                    writeIntTag(dos, "z", sz);
                    dos.writeByte(0);
                    writeTagHeader(dos, 9, "BlockStatePalette");
                    dos.writeByte(10);
                    dos.writeInt(palSize);
                    for (int p = 0; p < palSize; p++) {
                        String name = (p == 0 && indexZeroIsAir) ? "minecraft:air" : ("mod:blk_" + p);
                        writeStringTag(dos, "Name", name);
                        dos.writeByte(0);
                    }
                    writeLongArrayTag(dos, "BlockStates", packed);
                    dos.writeByte(0);
                    dos.writeByte(0);
                    dos.writeByte(0);
                });

                SchematicSpec spec = SpongeLitematicParser.parseLitematicCompound(
                        NbtSchematicParser.readNbtBytes(bytes), "lit_" + bits, "");
                int expectedNonAir = 0;
                int expectedSkippedAir = 0;
                List<BlockEntry> refBlocks = new ArrayList<>();
                int lin = 0;
                for (int y = 0; y < sy; y++) {
                    for (int z = 0; z < sz; z++) {
                        for (int x = 0; x < sx; x++, lin++) {
                            int idx = expectedLocal[lin];
                            if (indexZeroIsAir && idx == 0) {
                                expectedSkippedAir++;
                            } else {
                                expectedNonAir++;
                                refBlocks.add(new BlockEntry(x, y, z, idx));
                            }
                        }
                    }
                }
                Assertions.assertEquals(expectedNonAir, spec.blocks().size(),
                        "Non-air count mismatch for bits=" + bits + " air0=" + indexZeroIsAir);
                Assertions.assertEquals(refBlocks, spec.blocks(),
                        "Block list mismatch for bits=" + bits + " air0=" + indexZeroIsAir);
                if (expectedSkippedAir > 0) {
                    Assertions.assertEquals(expectedSkippedAir, spec.metadata().get("skippedAirBlocks").getAsInt(),
                            "skippedAir mismatch for bits=" + bits);
                } else {
                    Assertions.assertFalse(spec.metadata().has("skippedAirBlocks"));
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. FactoryVerifier strict ZERO-FAKE-PASS & optimized helpers
    // -------------------------------------------------------------------------

    @Test
    void factoryVerifierPreservesAllStrictEdgeCasesAndDotBracketPaths() {
        // queryJsonPath edge cases (single key, dot, nested brackets, numeric segment, double dot, invalid)
        JsonObject root = obj("""
                {
                  "Items": [{"id": "minecraft:iron_ingot", "count": 5}],
                  "FluidTanks": [{"stored": {"amount": 2500, "id": "minecraft:water"}}],
                  "matrix": [[10, 20], [30, 40]]
                }
                """);
        Assertions.assertEquals(5, FactoryVerifier.queryJsonPath(root, "Items[0].count").getAsInt());
        Assertions.assertEquals(2500, FactoryVerifier.queryJsonPath(root, "FluidTanks[0].stored.amount").getAsInt());
        Assertions.assertEquals(40, FactoryVerifier.queryJsonPath(root, "matrix[1][1]").getAsInt());
        Assertions.assertEquals(20, FactoryVerifier.queryJsonPath(root, "matrix.0.1").getAsInt());
        Assertions.assertEquals(2500, FactoryVerifier.queryJsonPath(root, " FluidTanks [ 0 ] .. stored . amount ").getAsInt());
        Assertions.assertNull(FactoryVerifier.queryJsonPath(root, "matrix[1"));
        Assertions.assertNull(FactoryVerifier.queryJsonPath(root, "matrix[99]"));
        Assertions.assertNull(FactoryVerifier.queryJsonPath(root, "matrix[abc]"));

        // IE dummy rejection vs master acceptance
        JsonObject ieDummy = obj("{\"blockId\":\"immersiveengineering:crusher\",\"properties\":{\"multiblockslave\":\"true\"},\"nbt\":{\"ie_mb\":{\"pos\":[0,0,0]}}}");
        JsonObject ieDummyBe = obj("{\"blockId\":\"immersiveengineering:crusher\",\"nbt\":{\"id\":\"immersiveengineering:crusher_dummy\",\"ie_mb\":{\"pos\":[0,0,0]}}}");
        JsonObject ieMaster = obj("{\"blockId\":\"immersiveengineering:crusher\",\"properties\":{\"multiblockslave\":\"false\"},\"nbt\":{\"id\":\"immersiveengineering:crusher_master\",\"ie_mb\":{\"pos\":[0,0,0]}}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("multiblock", null, ieDummy, "", "", "increase")));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("multiblock", null, ieDummyBe, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("multiblock", null, ieMaster, "", "", "increase")));

        // Draconic Evolution Energy Core strict validation
        JsonObject deUnformed = obj("{\"blockId\":\"draconicevolution:energy_core\",\"nbt\":{\"coreValid\":true,\"stabilizersValid\":false,\"active\":false}}");
        JsonObject deFormed = obj("{\"blockId\":\"draconicevolution:energy_core\",\"nbt\":{\"coreValid\":true,\"stabilizersValid\":true}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("multiblock", null, deUnformed, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("multiblock", null, deFormed, "", "", "increase")));

        // ZeroCore live multiblock provider & NBT fallback
        JsonObject zcFalse = obj("{\"blockId\":\"bigreactors:basic_reactorcontroller\",\"multiblock\":{\"provider\":\"zerocore\",\"assembled\":false}}");
        JsonObject zcTrue = obj("{\"blockId\":\"bigreactors:basic_reactorcontroller\",\"multiblock\":{\"provider\":\"zerocore\",\"assembled\":true}}");
        JsonObject zcNbt = obj("{\"blockId\":\"bigreactors:basic_reactorcontroller\",\"nbt\":{\"zcvase_payload\":{\"multiblockData\":{\"internaldata\":{\"x\":1}}}}}");
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof("multiblock", null, zcFalse, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("multiblock", null, zcTrue, "", "", "increase")));
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("multiblock", null, zcNbt, "", "", "increase")));

        // Mekanism EnergyContainers + BasicResourceContainer item_delta + case-insensitive short-name matching
        JsonObject mekE1 = obj("{\"nbt\":{\"EnergyContainers\":[{\"stored\":\"1000.0\"}]}}");
        JsonObject mekE2 = obj("{\"nbt\":{\"EnergyContainers\":[{\"stored\":\"5000.0\"}]}}");
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("energy_delta", mekE1, mekE2, "", "", "increase")));

        JsonObject mekI1 = obj("{\"nbt\":{\"Items\":[{\"container\":0,\"stored\":{\"type\":{\"id\":\"minecraft:gravel\"},\"amount\":4}}]}}");
        JsonObject mekI2 = obj("{\"nbt\":{\"Items\":[{\"container\":0,\"stored\":{\"type\":{\"id\":\"minecraft:gravel\"},\"amount\":12}}]}}");
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("item_delta", mekI1, mekI2, "", "GRAVEL", "increase")));

        // Create fluid_delta via TankContent.Variant + TitaniumData
        JsonObject cF1 = obj("{\"nbt\":{\"TankContent\":{\"Variant\":{\"fluid\":\"minecraft:lava\"},\"Amount\":500}}}");
        JsonObject cF2 = obj("{\"nbt\":{\"TankContent\":{\"Variant\":{\"fluid\":\"minecraft:lava\"},\"Amount\":1500}}}");
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("fluid_delta", cF1, cF2, "", "lava", "increase")));

        // Neutron Collector progress fallback
        JsonObject nc1 = obj("{\"blockId\":\"avaritia:neutron_collector\",\"nbt\":{\"progress\":120}}");
        JsonObject nc2 = obj("{\"blockId\":\"avaritia:neutron_collector\",\"nbt\":{\"progress\":160}}");
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof("item_delta", nc1, nc2, "", "", "increase")));

        // Bracket property parsing from blockStateString (zero-regex path)
        JsonObject bsSnap = obj("{\"blockStateString\":\"ae2:controller[state=online,powered=true]\"}");
        Assertions.assertTrue(passed(FactoryVerifier.evaluateProof(
                "me_online", null, bsSnap, "", "", "increase", "ae2:controller[state=online,powered=true]", 0.0)));
        Assertions.assertFalse(passed(FactoryVerifier.evaluateProof(
                "me_online", null, bsSnap, "", "", "increase", "ae2:controller[state=conflict]", 0.0)));
    }

    // -------------------------------------------------------------------------
    // 6. Large Schematic (64x32x64 = 131,072 voxels) RAM & Speedup Benchmarks
    // -------------------------------------------------------------------------

    @Test
    void largeSchematicParsingAndVerificationAchieveMajorRamAndSpeedupGains() throws IOException {
        final int sx = 64;
        final int sy = 32;
        final int sz = 64;
        final int volume = sx * sy * sz; // 131,072 voxels
        final int palSize = 48;          // realistic modded factory palette (<= 127 -> 1B/voxel grid, 4B/block list)

        String[] paletteStates = new String[palSize];
        paletteStates[0] = "minecraft:air";
        for (int i = 1; i < palSize; i++) {
            paletteStates[i] = (i % 3 == 0)
                    ? "create:mechanical_belt_" + i + "[facing=" + (i % 2 == 0 ? "north" : "east") + ",slope=horizontal]"
                    : ((i % 3 == 1)
                            ? "minecraft:stone_bricks_" + i
                            : "mekanism:basic_mechanical_pipe_" + i + "[up=false]");
        }

        // Generate ~50% filled realistic factory volume (~65,536 non-air blocks)
        int[] voxelPalette = new int[volume];
        int nonAirCount = 0;
        for (int y = 0; y < sy; y++) {
            for (int z = 0; z < sz; z++) {
                for (int x = 0; x < sx; x++) {
                    int idx = (y * sz + z) * sx + x;
                    boolean solid = (y < 2) || ((x & 1) == 0 && y < 24) || (((x + y + z) % 5) == 0);
                    if (solid) {
                        voxelPalette[idx] = 1 + ((x * 7 + y * 13 + z * 3) % (palSize - 1));
                        nonAirCount++;
                    } else {
                        voxelPalette[idx] = 0;
                    }
                }
            }
        }

        // 1. Build large synthetic .nbt, .schem, and .litematic payloads
        byte[] nbtBytes = buildLargeNbt(sx, sy, sz, paletteStates, voxelPalette);
        byte[] schemBytes = buildLargeSponge(sx, sy, sz, paletteStates, voxelPalette);
        byte[] litematicBytes = buildLargeLitematic(sx, sy, sz, paletteStates, voxelPalette);

        // Parse all 3 formats and verify identical block counts and BOMs
        SchematicSpec nbtSpec = NbtSchematicParser.parseBytes(nbtBytes, "factory64_nbt", "");
        SchematicSpec schemSpec = SpongeLitematicParser.parseSpongeCompound(
                NbtSchematicParser.readNbtBytes(schemBytes), "factory64_schem", "");
        SchematicSpec litSpec = SpongeLitematicParser.parseLitematicCompound(
                NbtSchematicParser.readNbtBytes(litematicBytes), "factory64_lit", "");

        Assertions.assertEquals(nonAirCount, nbtSpec.blocks().size());
        Assertions.assertEquals(nonAirCount, schemSpec.blocks().size());
        Assertions.assertEquals(nonAirCount, litSpec.blocks().size());
        Assertions.assertEquals(nbtSpec.blocks(), schemSpec.blocks());
        Assertions.assertEquals(nbtSpec.blocks(), litSpec.blocks());

        // 2. Verify RAM footprint (>50% reduction; actually >88% for CompactBlockList & >95% for CompactSchematicGrid)
        CompactBlockList compactBlocks = (CompactBlockList) nbtSpec.blocks();
        long compactBlockBytes = compactBlocks.estimatedMemoryBytes();
        long naiveArrayListBlockEntryBytes = (long) nonAirCount * 36L; // 32B BlockEntry + 4B ref
        Assertions.assertTrue(compactBlockBytes < naiveArrayListBlockEntryBytes / 2,
                "CompactBlockList must cut RAM by >50% (got " + compactBlockBytes + " vs " + naiveArrayListBlockEntryBytes + ")");

        CompactSchematicGrid grid = FactoryVerifier.buildCompactGrid(nbtSpec);
        long compactGridBytes = grid.estimatedMemoryBytes();
        // Naive HashMap<BlockPos, String>: 32B BlockPos + 32B HashMap.Node + ~8B table slot = ~72 B/block
        long naiveHashMapBytes = (long) nonAirCount * 72L;
        Assertions.assertTrue(compactGridBytes < naiveHashMapBytes / 2,
                "CompactSchematicGrid must cut RAM by >50% (got " + compactGridBytes + " vs " + naiveHashMapBytes + ")");

        // 3. Verify structural verification accuracy (with injected missing & mismatched blocks)
        String[] worldFlat = new String[volume];
        for (int i = 0; i < volume; i++) {
            worldFlat[i] = paletteStates[voxelPalette[i]];
        }
        // Inject 3 missing blocks and 2 mismatched blocks at known non-air positions
        int injectedMissing = 0;
        int injectedMismatch = 0;
        for (int i = 0; i < volume && (injectedMissing < 3 || injectedMismatch < 2); i++) {
            if (voxelPalette[i] != 0) {
                if (injectedMissing < 3) {
                    worldFlat[i] = "minecraft:air";
                    injectedMissing++;
                } else {
                    worldFlat[i] = "minecraft:cobblestone";
                    injectedMismatch++;
                }
            }
        }
        FactoryVerifier.BlockStateSampler worldSampler = (wx, wy, wz) -> {
            if (wx < 0 || wx >= sx || wy < 0 || wy >= sy || wz < 0 || wz >= sz) return "minecraft:air";
            return worldFlat[(wy * sz + wz) * sx + wx];
        };

        SchematicVerificationResult specRes = FactoryVerifier.verifySchematicPlacement(
                nbtSpec, 0, 0, 0, worldSampler, true, 10);
        SchematicVerificationResult gridRes = FactoryVerifier.verifyGridPlacement(
                grid, 0, 0, 0, worldSampler, true, 10);

        Assertions.assertFalse(specRes.passed());
        Assertions.assertEquals(nonAirCount, specRes.totalExpected());
        Assertions.assertEquals(3, specRes.missing());
        Assertions.assertEquals(2, specRes.mismatched());
        Assertions.assertEquals(nonAirCount - 5, specRes.matched());
        Assertions.assertEquals(5, specRes.sampleMismatches().size());

        Assertions.assertEquals(specRes.totalExpected(), gridRes.totalExpected());
        Assertions.assertEquals(specRes.matched(), gridRes.matched());
        Assertions.assertEquals(specRes.missing(), gridRes.missing());
        Assertions.assertEquals(specRes.mismatched(), gridRes.mismatched());

        // 4. Measure ThreadMXBean allocation & timing: streaming .nbt parse vs DOM parse,
        //    and CompactSchematicGrid verify vs boxed HashMap<BoxedCoord, String> reference!
        java.lang.management.ThreadMXBean rawMx = ManagementFactory.getThreadMXBean();
        if (rawMx instanceof com.sun.management.ThreadMXBean sun && sun.isThreadAllocatedMemorySupported()) {
            try {
                if (!sun.isThreadAllocatedMemoryEnabled()) {
                    sun.setThreadAllocatedMemoryEnabled(true);
                }
            } catch (Throwable ignored) {
                return;
            }

            // Warmup both streaming and DOM .nbt parse
            long sink = 0;
            for (int i = 0; i < 3; i++) {
                sink += NbtSchematicParser.parseBytes(nbtBytes, "w", "").blocks().size();
                sink += NbtSchematicParser.parseCompound(NbtSchematicParser.readNbtBytes(nbtBytes), "w", "").blocks().size();
            }

            long domAllocBefore = sun.getCurrentThreadAllocatedBytes();
            long domT0 = System.nanoTime();
            for (int i = 0; i < 3; i++) {
                sink += NbtSchematicParser.parseCompound(NbtSchematicParser.readNbtBytes(nbtBytes), "b", "").blocks().size();
            }
            long domNs = System.nanoTime() - domT0;
            long domAlloc = sun.getCurrentThreadAllocatedBytes() - domAllocBefore;

            long streamAllocBefore = sun.getCurrentThreadAllocatedBytes();
            long streamT0 = System.nanoTime();
            for (int i = 0; i < 3; i++) {
                sink += NbtSchematicParser.parseBytes(nbtBytes, "b", "").blocks().size();
            }
            long streamNs = System.nanoTime() - streamT0;
            long streamAlloc = sun.getCurrentThreadAllocatedBytes() - streamAllocBefore;

            Assertions.assertTrue(streamAlloc < domAlloc / 2,
                    "Streaming .nbt parse must cut allocations by >50% vs DOM (stream=" + streamAlloc + " B, dom=" + domAlloc + " B)");
            Assertions.assertTrue(streamNs < domNs,
                    "Streaming .nbt parse must be faster than DOM (stream=" + (streamNs / 1_000_000.0)
                            + " ms, dom=" + (domNs / 1_000_000.0) + " ms)");

            // Compare CompactSchematicGrid build+verify vs naive boxed HashMap<BoxedPos, String> build+verify
            record BoxedPos(int x, int y, int z) {
            }
            for (int i = 0; i < 3; i++) {
                CompactSchematicGrid g = FactoryVerifier.buildCompactGrid(nbtSpec);
                sink += FactoryVerifier.verifyGridPlacement(g, 0, 0, 0, worldSampler, true, 5).matched();
                Map<BoxedPos, String> naiveMap = new HashMap<>();
                for (BlockEntry b : nbtSpec.blocks()) {
                    naiveMap.put(new BoxedPos(b.x(), b.y(), b.z()), nbtSpec.palette().get(b.paletteIndex()));
                }
                int m = 0;
                for (Map.Entry<BoxedPos, String> e : naiveMap.entrySet()) {
                    BoxedPos p = e.getKey();
                    if (e.getValue().equals(worldSampler.blockStateAt(p.x(), p.y(), p.z()))) m++;
                }
                sink += m;
            }

            long naiveAlloc0 = sun.getCurrentThreadAllocatedBytes();
            long naiveT0 = System.nanoTime();
            for (int i = 0; i < 5; i++) {
                Map<BoxedPos, String> naiveMap = new HashMap<>();
                for (BlockEntry b : nbtSpec.blocks()) {
                    naiveMap.put(new BoxedPos(b.x(), b.y(), b.z()), nbtSpec.palette().get(b.paletteIndex()));
                }
                int m = 0;
                for (Map.Entry<BoxedPos, String> e : naiveMap.entrySet()) {
                    BoxedPos p = e.getKey();
                    if (e.getValue().equals(worldSampler.blockStateAt(p.x(), p.y(), p.z()))) m++;
                }
                sink += m;
            }
            long naiveVerifyNs = System.nanoTime() - naiveT0;
            long naiveVerifyAlloc = sun.getCurrentThreadAllocatedBytes() - naiveAlloc0;

            long optAlloc0 = sun.getCurrentThreadAllocatedBytes();
            long optT0 = System.nanoTime();
            for (int i = 0; i < 5; i++) {
                CompactSchematicGrid g = FactoryVerifier.buildCompactGrid(nbtSpec);
                sink += FactoryVerifier.verifyGridPlacement(g, 0, 0, 0, worldSampler, true, 5).matched();
            }
            long optVerifyNs = System.nanoTime() - optT0;
            long optVerifyAlloc = sun.getCurrentThreadAllocatedBytes() - optAlloc0;

            System.out.printf(
                    "[W16-SCHEM-BENCH] 64x32x64 (131k voxels, %d non-air): CompactBlockList=%d B vs ArrayList=%d B (-%.1f%%); "
                            + "CompactGrid=%d B vs HashMap=%d B (-%.1f%%); "
                            + "NBT stream=%.2f ms (%d KB) vs DOM=%.2f ms (%d KB) (%.2fx, -%.1f%% alloc); "
                            + "Grid verify=%.2f ms (%d KB) vs HashMap=%.2f ms (%d KB) (%.2fx, -%.1f%% alloc)%n",
                    nonAirCount,
                    compactBlockBytes, naiveArrayListBlockEntryBytes,
                    100.0 * (1.0 - (double) compactBlockBytes / naiveArrayListBlockEntryBytes),
                    compactGridBytes, naiveHashMapBytes,
                    100.0 * (1.0 - (double) compactGridBytes / naiveHashMapBytes),
                    streamNs / 3_000_000.0, streamAlloc / 3072L,
                    domNs / 3_000_000.0, domAlloc / 3072L,
                    (double) domNs / Math.max(1L, streamNs),
                    100.0 * (1.0 - (double) streamAlloc / Math.max(1L, domAlloc)),
                    optVerifyNs / 5_000_000.0, optVerifyAlloc / 5120L,
                    naiveVerifyNs / 5_000_000.0, naiveVerifyAlloc / 5120L,
                    (double) naiveVerifyNs / Math.max(1L, optVerifyNs),
                    100.0 * (1.0 - (double) optVerifyAlloc / Math.max(1L, naiveVerifyAlloc)));

            Assertions.assertTrue(optVerifyAlloc < naiveVerifyAlloc / 4,
                    "Compact grid build+verify must cut allocations by >75% vs HashMap<Pos,String> (opt="
                            + optVerifyAlloc + " B, naive=" + naiveVerifyAlloc + " B)");
            Assertions.assertTrue(optVerifyNs * 3L < naiveVerifyNs,
                    "Compact grid build+verify must be >3x faster than HashMap<Pos,String> (opt="
                            + (optVerifyNs / 1_000_000.0) + " ms, naive=" + (naiveVerifyNs / 1_000_000.0) + " ms)");
            Assertions.assertTrue(sink != Long.MIN_VALUE);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static boolean passed(JsonObject verdict) {
        return verdict.has("passed") && verdict.get("passed").getAsBoolean();
    }

    private static JsonObject obj(String json) {
        return JsonParser.parseString(json).getAsJsonObject();
    }

    private static byte[] buildLargeNbt(int sx, int sy, int sz, String[] palette, int[] voxels) throws IOException {
        return rawNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "DataVersion", 4325);
            writeIntListTag(dos, "size", sx, sy, sz);

            writeTagHeader(dos, 9, "palette");
            dos.writeByte(10);
            dos.writeInt(palette.length);
            for (String st : palette) {
                int br = st.indexOf('[');
                if (br < 0) {
                    writeStringTag(dos, "Name", st);
                } else {
                    writeStringTag(dos, "Name", st.substring(0, br));
                    writeTagHeader(dos, 10, "Properties");
                    String inner = st.substring(br + 1, st.length() - 1);
                    for (String kv : inner.split(",")) {
                        int eq = kv.indexOf('=');
                        writeStringTag(dos, kv.substring(0, eq), kv.substring(eq + 1));
                    }
                    dos.writeByte(0);
                }
                dos.writeByte(0);
            }

            writeTagHeader(dos, 9, "blocks");
            dos.writeByte(10);
            dos.writeInt(voxels.length);
            int idx = 0;
            for (int y = 0; y < sy; y++) {
                for (int z = 0; z < sz; z++) {
                    for (int x = 0; x < sx; x++, idx++) {
                        writeIntListTag(dos, "pos", x, y, z);
                        writeIntTag(dos, "state", voxels[idx]);
                        dos.writeByte(0);
                    }
                }
            }
            dos.writeByte(0);
        });
    }

    private static byte[] buildLargeSponge(int sx, int sy, int sz, String[] palette, int[] voxels) throws IOException {
        byte[] blockData = encodeVarints(voxels);
        return rawNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "Version", 2);
            writeShortTag(dos, "Width", (short) sx);
            writeShortTag(dos, "Height", (short) sy);
            writeShortTag(dos, "Length", (short) sz);
            writeTagHeader(dos, 10, "Palette");
            for (int i = 0; i < palette.length; i++) {
                writeIntTag(dos, palette[i], i);
            }
            dos.writeByte(0);
            writeByteArrayTag(dos, "BlockData", blockData);
            dos.writeByte(0);
        });
    }

    private static byte[] buildLargeLitematic(int sx, int sy, int sz, String[] palette, int[] voxels) throws IOException {
        int bits = Math.max(2, 32 - Integer.numberOfLeadingZeros(Math.max(1, palette.length - 1)));
        long[] packed = packLitematicBits(voxels, bits);
        return rawNbt(dos -> {
            writeTagHeader(dos, 10, "");
            writeIntTag(dos, "Version", 6);
            writeTagHeader(dos, 10, "Regions");
            writeTagHeader(dos, 10, "Main");
            writeTagHeader(dos, 10, "Position");
            writeIntTag(dos, "x", 0);
            writeIntTag(dos, "y", 0);
            writeIntTag(dos, "z", 0);
            dos.writeByte(0);
            writeTagHeader(dos, 10, "Size");
            writeIntTag(dos, "x", sx);
            writeIntTag(dos, "y", sy);
            writeIntTag(dos, "z", sz);
            dos.writeByte(0);
            writeTagHeader(dos, 9, "BlockStatePalette");
            dos.writeByte(10);
            dos.writeInt(palette.length);
            for (String st : palette) {
                int br = st.indexOf('[');
                if (br < 0) {
                    writeStringTag(dos, "Name", st);
                } else {
                    writeStringTag(dos, "Name", st.substring(0, br));
                    writeTagHeader(dos, 10, "Properties");
                    String inner = st.substring(br + 1, st.length() - 1);
                    for (String kv : inner.split(",")) {
                        int eq = kv.indexOf('=');
                        writeStringTag(dos, kv.substring(0, eq), kv.substring(eq + 1));
                    }
                    dos.writeByte(0);
                }
                dos.writeByte(0);
            }
            writeLongArrayTag(dos, "BlockStates", packed);
            dos.writeByte(0);
            dos.writeByte(0);
            dos.writeByte(0);
        });
    }

    private static byte[] encodeVarints(int... values) {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(values.length);
        for (int v : values) {
            int cur = v;
            while ((cur & ~0x7F) != 0) {
                baos.write((cur & 0x7F) | 0x80);
                cur >>>= 7;
            }
            baos.write(cur);
        }
        return baos.toByteArray();
    }

    private static long[] packLitematicBits(int[] indices, int bits) {
        long totalBits = (long) indices.length * bits;
        int numLongs = (int) ((totalBits + 63L) / 64L);
        long[] out = new long[numLongs];
        long mask = (1L << bits) - 1L;
        for (int i = 0; i < indices.length; i++) {
            long startBit = (long) i * bits;
            int startLong = (int) (startBit >>> 6);
            int startOffset = (int) (startBit & 63);
            long val = indices[i] & mask;
            out[startLong] |= (val << startOffset);
            if (startOffset + bits > 64) {
                out[startLong + 1] |= (val >>> (64 - startOffset));
            }
        }
        return out;
    }

    @FunctionalInterface
    private interface NbtWriter {
        void write(DataOutputStream dos) throws IOException;
    }

    private static byte[] rawNbt(NbtWriter writer) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(4096);
        try (DataOutputStream dos = new DataOutputStream(baos)) {
            writer.write(dos);
        }
        return baos.toByteArray();
    }

    private static byte[] gzipNbt(NbtWriter writer) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(4096);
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

    private static void writeStringTag(DataOutputStream dos, String name, String v) throws IOException {
        writeTagHeader(dos, 8, name);
        dos.writeUTF(v);
    }

    private static void writeIntListTag(DataOutputStream dos, String name, int... vals) throws IOException {
        writeTagHeader(dos, 9, name);
        dos.writeByte(3);
        dos.writeInt(vals.length);
        for (int v : vals) dos.writeInt(v);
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
