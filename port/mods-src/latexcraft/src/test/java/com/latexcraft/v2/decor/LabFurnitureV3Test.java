package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import com.latexcraft.v2.decor.LabFurnitureBlock.ParticleProfile;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.core.Direction;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Phase v1.0.61 Track H ({@link ModLabFurnitureV3}):
 * 8 handcrafted Lab, Containment &amp; Lounge 3D furniture blocks with Studio LabPBR 1.3 maps,
 * directional waterlogged VoxelShapes, zero Z-fighting geometry, MC 26.4 assets/loot/recipes,
 * and EN/IT localization fragment parity.
 */
class LabFurnitureV3Test {

    private static final List<String> EXPECTED_IDS = List.of(
            "bubbling_specimen_tube",
            "latex_holo_projector",
            "industrial_pressure_gauge",
            "neon_containment_sign",
            "velvet_lounge_sofa",
            "obsidian_sovereign_throne",
            "chrome_lab_desk",
            "glossy_display_plinth"
    );

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui",
            "ground",
            "fixed",
            "head",
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "firstperson_righthand",
            "firstperson_lefthand"
    );

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path testRes;
    private static Path decorJavaDir;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        testRes = moduleRoot.resolve(Path.of("src", "test", "resources"));
        decorJavaDir = moduleRoot.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2", "decor"));
    }

    @Test
    void canonicalIdsAndStandaloneRegistrationContractAreCompleteAndDisjoint() {
        assertEquals(EXPECTED_IDS, ModLabFurnitureV3.REGISTERED_BLOCK_IDS);
        assertEquals(EXPECTED_IDS, ModLabFurnitureV3.ALL_BLOCK_IDS);
        assertEquals(8, new HashSet<>(ModLabFurnitureV3.REGISTERED_BLOCK_IDS).size());
        assertEquals(8, ModLabFurnitureV3.FurnitureType.values().length);

        Set<String> v1Blocks = new HashSet<>(ModIds.BLOCK_IDS);
        for (String id : EXPECTED_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid block path: " + id);
            assertFalse(v1Blocks.contains(id), "ID collision with v1 block: " + id);
            assertTrue(ModIdsV2.BLOCK_IDS.contains(id), "Expected wired into ModIdsV2.BLOCK_IDS: " + id);
        }

        // Verify standalone DeferredRegister registration contract
        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        ModLabFurnitureV3.RegisteredLabFurniture reg = ModLabFurnitureV3.register(blocks, items);
        assertNotNull(reg);
        assertEquals(reg, ModLabFurnitureV3.getRegistered());

        List<DeferredBlock<LabFurnitureBlock>> regBlocks = reg.blocksAsList();
        List<DeferredItem<net.minecraft.world.item.BlockItem>> regItems = reg.itemsAsList();
        assertEquals(8, regBlocks.size());
        assertEquals(8, regItems.size());

        for (int i = 0; i < EXPECTED_IDS.size(); i++) {
            assertEquals(ModIdsV2.MOD_ID + ":" + EXPECTED_IDS.get(i), regBlocks.get(i).getId().toString());
            assertEquals(ModIdsV2.MOD_ID + ":" + EXPECTED_IDS.get(i), regItems.get(i).getId().toString());
        }
    }

    @Test
    void furnitureMetadataLightLevelsParticleProfilesAndVoxelRotationsAreValid() {
        assertEquals(11, ModLabFurnitureV3.LIGHT_LEVELS.get("bubbling_specimen_tube"));
        assertEquals(10, ModLabFurnitureV3.LIGHT_LEVELS.get("latex_holo_projector"));
        assertEquals(12, ModLabFurnitureV3.LIGHT_LEVELS.get("neon_containment_sign"));
        assertEquals(0, ModLabFurnitureV3.LIGHT_LEVELS.get("industrial_pressure_gauge"));
        assertEquals(0, ModLabFurnitureV3.LIGHT_LEVELS.get("velvet_lounge_sofa"));
        assertEquals(4, ModLabFurnitureV3.LIGHT_LEVELS.get("obsidian_sovereign_throne"));
        assertEquals(0, ModLabFurnitureV3.LIGHT_LEVELS.get("chrome_lab_desk"));
        assertEquals(5, ModLabFurnitureV3.LIGHT_LEVELS.get("glossy_display_plinth"));

        assertEquals(ParticleProfile.BUBBLING_SPECIMEN, ModLabFurnitureV3.FurnitureType.BUBBLING_SPECIMEN_TUBE.particleProfile());
        assertEquals(ParticleProfile.HOLO_PROJECTOR, ModLabFurnitureV3.FurnitureType.LATEX_HOLO_PROJECTOR.particleProfile());
        assertTrue(ModLabFurnitureV3.FurnitureType.INDUSTRIAL_PRESSURE_GAUGE.preferWallFacing());
        assertTrue(ModLabFurnitureV3.FurnitureType.NEON_CONTAINMENT_SIGN.preferWallFacing());

        for (ModLabFurnitureV3.FurnitureType type : ModLabFurnitureV3.FurnitureType.values()) {
            assertFalse(type.northBoxes().isEmpty(), type.blockId() + " must define northBoxes");
            for (BoxBounds north : type.northBoxes()) {
                double baseVol = volume(north);
                assertTrue(baseVol > 0.0);
                for (Direction dir : List.of(Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST)) {
                    BoxBounds rot = north.rotateFromNorth(dir);
                    assertEquals(north.minY(), rot.minY(), 1e-6);
                    assertEquals(north.maxY(), rot.maxY(), 1e-6);
                    assertEquals(baseVol, volume(rot), 1e-6, "Rotation must preserve box volume");
                }
                // 4 clockwise rotations (NORTH -> EAST -> SOUTH -> WEST -> NORTH) return identically
                BoxBounds fourTimes = north
                        .rotateFromNorth(Direction.EAST)
                        .rotateFromNorth(Direction.EAST)
                        .rotateFromNorth(Direction.EAST)
                        .rotateFromNorth(Direction.EAST);
                assertEquals(north.minX(), fourTimes.minX(), 1e-6);
                assertEquals(north.minZ(), fourTimes.minZ(), 1e-6);
                assertEquals(north.maxX(), fourTimes.maxX(), 1e-6);
                assertEquals(north.maxZ(), fourTimes.maxZ(), 1e-6);
            }
        }
    }

    @Test
    void blockImplementationIsWaterloggedNonOccludingZeroGcAndServerSafe() throws IOException {
        String blockSrc = Files.readString(decorJavaDir.resolve("LabFurnitureBlock.java"), StandardCharsets.UTF_8);
        String regSrc = Files.readString(decorJavaDir.resolve("ModLabFurnitureV3.java"), StandardCharsets.UTF_8);

        assertTrue(blockSrc.contains("implements SimpleWaterloggedBlock"));
        assertTrue(blockSrc.contains("BlockStateProperties.HORIZONTAL_FACING"));
        assertTrue(blockSrc.contains("BlockStateProperties.WATERLOGGED"));
        assertTrue(blockSrc.contains("return Shapes.empty();"));
        assertTrue(blockSrc.contains("protected boolean useShapeForLightOcclusion(BlockState state)"));
        assertTrue(blockSrc.contains("public void animateTick("));
        assertTrue(blockSrc.contains("private static final DustParticleOptions SPECIMEN_CYAN_DUST"));
        assertTrue(blockSrc.contains("private static final DustParticleOptions HOLO_CYAN_DUST"));

        // Ensure zero per-tick DustParticleOptions allocation inside animateTick helpers
        int animIdx = blockSrc.indexOf("public void animateTick(");
        assertTrue(animIdx > 0);
        String animSection = blockSrc.substring(animIdx);
        assertFalse(animSection.contains("new DustParticleOptions"),
                "animateTick must reuse static pre-allocated DustParticleOptions (zero GC)");

        // Dedicated-server safety
        assertFalse(blockSrc.contains("net.minecraft.client"));
        assertFalse(regSrc.contains("net.minecraft.client"));
        assertTrue(regSrc.contains(".noOcclusion()"));
    }

    @Test
    void allBlockstates3dModelsItemsAndZeroZFightingPassStrictChecks() throws IOException {
        Set<String> referencedTextures = new LinkedHashSet<>();

        for (String id : EXPECTED_IDS) {
            // 1. Blockstate
            Path bsPath = mainRes.resolve(Path.of("assets", "latexcraft", "blockstates", id + ".json"));
            JsonObject bs = readJsonNoBom(bsPath);
            JsonObject variants = bs.getAsJsonObject("variants");
            assertNotNull(variants, "Missing variants in " + bsPath);
            Map<String, Integer> expectedY = Map.of(
                    "facing=north", 0,
                    "facing=east", 90,
                    "facing=south", 180,
                    "facing=west", 270
            );
            assertEquals(expectedY.keySet(), variants.keySet(), "Facing variants mismatch in " + id);
            for (var e : expectedY.entrySet()) {
                JsonObject v = variants.getAsJsonObject(e.getKey());
                assertEquals("latexcraft:block/" + id, v.get("model").getAsString());
                int actualY = v.has("y") ? v.get("y").getAsInt() : 0;
                assertEquals(e.getValue().intValue(), actualY, "Wrong y rotation for " + id + " " + e.getKey());
            }

            // 2. 3D Block Model
            Path bmPath = mainRes.resolve(Path.of("assets", "latexcraft", "models", "block", id + ".json"));
            JsonObject bm = readJsonNoBom(bmPath);
            if (id.equals("bubbling_specimen_tube") || id.equals("latex_holo_projector")) {
                assertEquals("translucent", bm.get("render_type").getAsString(), id + " must use translucent render_type");
            }
            JsonObject textures = bm.getAsJsonObject("textures");
            assertNotNull(textures);
            assertTrue(textures.has("particle"), id + " missing particle texture");
            for (var te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:block/"), "Unexpected texture ref: " + ref);
                referencedTextures.add(ref.substring("latexcraft:block/".length()));
            }

            JsonArray elements = bm.getAsJsonArray("elements");
            assertNotNull(elements);
            assertTrue(elements.size() >= 10 && elements.size() <= 36,
                    id + " element count out of [10..36]: " + elements.size());

            List<double[]> unrotFrom = new ArrayList<>();
            List<double[]> unrotTo = new ArrayList<>();
            List<JsonObject> unrotElems = new ArrayList<>();

            for (JsonElement elRaw : elements) {
                JsonObject el = elRaw.getAsJsonObject();
                double[] f = readVec3(el.getAsJsonArray("from"));
                double[] t = readVec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(f[a] >= 0.0 && f[a] < t[a] && t[a] <= 16.0,
                            id + " element bounds out of [0..16]");
                }
                if (el.has("rotation")) {
                    double angle = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATIONS.contains(angle), id + " invalid MC rotation angle: " + angle);
                } else {
                    unrotFrom.add(f);
                    unrotTo.add(t);
                    unrotElems.add(el);
                }
                JsonObject faces = el.getAsJsonObject("faces");
                assertTrue(faces.size() >= 1);
                for (var fe : faces.entrySet()) {
                    String tRef = fe.getValue().getAsJsonObject().get("texture").getAsString();
                    assertTrue(tRef.startsWith("#") && textures.has(tRef.substring(1)),
                            id + " unresolved face texture " + tRef);
                }
            }

            // Strict 3D AABB non-overlap check across unrotated elements
            for (int i = 0; i < unrotElems.size(); i++) {
                for (int j = i + 1; j < unrotElems.size(); j++) {
                    double ox = Math.min(unrotTo.get(i)[0], unrotTo.get(j)[0]) - Math.max(unrotFrom.get(i)[0], unrotFrom.get(j)[0]);
                    double oy = Math.min(unrotTo.get(i)[1], unrotTo.get(j)[1]) - Math.max(unrotFrom.get(i)[1], unrotFrom.get(j)[1]);
                    double oz = Math.min(unrotTo.get(i)[2], unrotTo.get(j)[2]) - Math.max(unrotFrom.get(i)[2], unrotFrom.get(j)[2]);
                    assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4,
                            id + " AABB overlap between unrotated elements " + i + " and " + j);
                }
            }

            // Strict exact & near-coplanar Z-fighting check (tolerance 0.05px)
            List<FaceQuad> quads = collectFaceQuads(unrotElems, unrotFrom, unrotTo);
            for (int i = 0; i < quads.size(); i++) {
                FaceQuad a = quads.get(i);
                for (int j = i + 1; j < quads.size(); j++) {
                    FaceQuad b = quads.get(j);
                    if (a.elemIdx == b.elemIdx || a.axis != b.axis) {
                        continue;
                    }
                    if (Math.abs(a.coord - b.coord) <= 0.05) {
                        double o1 = Math.min(a.max1, b.max1) - Math.max(a.min1, b.min1);
                        double o2 = Math.min(a.max2, b.max2) - Math.max(a.min2, b.min2);
                        assertFalse(o1 > 1e-4 && o2 > 1e-4,
                                id + " coplanar Z-fighting between elem " + a.elemIdx + "(" + a.face + ") and "
                                        + b.elemIdx + "(" + b.face + ")");
                    }
                }
            }

            // 3. MC 26.4 items/<id>.json
            Path itemDefPath = mainRes.resolve(Path.of("assets", "latexcraft", "items", id + ".json"));
            JsonObject itemDef = readJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, modelObj.get("model").getAsString());

            // 4. models/item/<id>.json with 8-slot calibrated display
            Path itemModelPath = mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", id + ".json"));
            JsonObject itemModel = readJsonNoBom(itemModelPath);
            assertEquals("latexcraft:block/" + id, itemModel.get("parent").getAsString());
            JsonObject display = itemModel.getAsJsonObject("display");
            assertNotNull(display, id + " item model missing display calibration");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), id + " item model missing display slot: " + slot);
            }
        }

        // Verify all 16 dedicated 64x64 LabPBR texture sets (diffuse + _n + _s)
        assertEquals(16, referencedTextures.size(), "Expected 16 dedicated textures (2 per block)");
        Path texDir = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "block"));
        for (String stem : referencedTextures) {
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse texture: " + stem);
            assertNotNull(norm, "Missing _n texture: " + stem);
            assertNotNull(spec, "Missing _s texture: " + stem);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());
            verifyStudioLabPbr(stem, norm, spec);
        }
    }

    @Test
    void lootTablesRecipesAndBilingualLangFragmentMeetMc264Invariants() throws IOException {
        for (String id : EXPECTED_IDS) {
            // Loot table (MC 26.4 singular 'condition' + random_sequence)
            Path ltPath = mainRes.resolve(Path.of("data", "latexcraft", "loot_table", "blocks", id + ".json"));
            JsonObject lt = readJsonNoBom(ltPath);
            assertEquals("minecraft:block", lt.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, lt.get("random_sequence").getAsString());
            JsonObject pool = lt.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition") && !pool.has("conditions"),
                    id + " loot table must use MC 26.4 singular 'condition'");
            assertEquals("minecraft:survives_explosion", pool.getAsJsonObject("condition").get("type").getAsString());
            assertEquals("latexcraft:" + id,
                    pool.getAsJsonArray("entries").get(0).getAsJsonObject().get("name").getAsString());

            // Crafting recipe (MC 26.4 string ingredients + result.id)
            Path rcPath = mainRes.resolve(Path.of("data", "latexcraft", "recipe", "v61_" + id + ".json"));
            JsonObject rc = readJsonNoBom(rcPath);
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            JsonObject res = rc.getAsJsonObject("result");
            assertEquals("latexcraft:" + id, res.get("id").getAsString());
            assertTrue(res.get("count").getAsInt() >= 1);
            for (var ke : rc.getAsJsonObject("key").entrySet()) {
                assertTrue(ke.getValue().isJsonPrimitive() && ke.getValue().getAsJsonPrimitive().isString(),
                        "MC 26.4 recipe key must use string ingredient in v61_" + id);
            }
        }

        // Bilingual EN/IT localization fragment (100% parity, 0 BOM)
        Path langPath = testRes.resolve(Path.of("_fragments", "_v61_furniture_lang.json"));
        JsonObject lang = readJsonNoBom(langPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "EN/IT key sets must match 100%");
        assertEquals(8, en.size());
        for (String id : EXPECTED_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key), "Missing EN key: " + key);
            assertTrue(it.has(key), "Missing IT key: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank());
            assertFalse(itVal.isBlank());
            assertFalse(enVal.equals(itVal), "Italian translation must be localized for " + key);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static double volume(BoxBounds b) {
        return (b.maxX() - b.minX()) * (b.maxY() - b.minY()) * (b.maxZ() - b.minZ());
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private record FaceQuad(int elemIdx, String face, int axis, double coord,
                            double min1, double max1, double min2, double max2) {}

    private static List<FaceQuad> collectFaceQuads(
            List<JsonObject> elems,
            List<double[]> froms,
            List<double[]> tos
    ) {
        List<FaceQuad> out = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            double[] f = froms.get(i);
            double[] t = tos.get(i);
            JsonObject faces = elems.get(i).getAsJsonObject("faces");
            for (String face : faces.keySet()) {
                int axis = switch (face) {
                    case "west", "east" -> 0;
                    case "down", "up" -> 1;
                    default -> 2;
                };
                boolean maxSide = face.equals("east") || face.equals("up") || face.equals("south");
                double coord = maxSide ? t[axis] : f[axis];
                int a1 = (axis == 0) ? 1 : 0;
                int a2 = (axis == 2) ? 1 : 2;
                out.add(new FaceQuad(i, face, axis, coord, f[a1], t[a1], f[a2], t[a2]));
            }
        }
        return out;
    }

    private static void verifyStudioLabPbr(String stem, BufferedImage norm, BufferedImage spec) {
        int count = 64 * 64;
        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        for (int y = 0; y < 64; y++) {
            for (int x = 0; x < 64; x++) {
                int nArgb = norm.getRGB(x, y);
                int na = (nArgb >>> 24) & 0xFF;
                int nr = (nArgb >>> 16) & 0xFF;
                int ng = (nArgb >>> 8) & 0xFF;
                int nb = nArgb & 0xFF;
                assertTrue(nr >= 104 && nr <= 152, stem + " _n R out of [104..152]: " + nr);
                assertTrue(ng >= 104 && ng <= 152, stem + " _n G out of [104..152]: " + ng);
                assertTrue(nb >= 215, stem + " _n B (AO) < 215: " + nb);
                assertTrue(na >= 190, stem + " _n A (POM) < 190: " + na);
                sumR += nr;
                sumG += ng;
                sumR2 += (double) nr * nr;
                sumG2 += (double) ng * ng;

                int sArgb = spec.getRGB(x, y);
                int sa = (sArgb >>> 24) & 0xFF;
                int sr = (sArgb >>> 16) & 0xFF;
                int sg = (sArgb >>> 8) & 0xFF;
                assertTrue(sa >= 1, stem + " _s A == 0");
                if (sg >= 230) {
                    assertTrue(sr <= 185, stem + " metallic _s R > 185: " + sr);
                }
            }
        }
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / count - (sumR / count) * (sumR / count)));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / count - (sumG / count) * (sumG / count)));
        assertTrue(stdR <= 10.0 && stdG <= 10.0,
                stem + " _n std > 10.0: (" + stdR + ", " + stdG + ")");
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
