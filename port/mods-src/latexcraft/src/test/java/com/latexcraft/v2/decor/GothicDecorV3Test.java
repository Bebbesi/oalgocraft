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
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track-H (v1.0.61) integrity test for all 8 Handcrafted Gothic &amp; Cathedral 3D
 * Decor blocks in {@link ModGothicDecorV3}:
 * verifies registration contract, {@link SimpleWaterloggedBlock} &amp; occlusion safety,
 * multi-element 3D models with strict zero coplanar Z-fighting, Studio LabPBR 1.3 texture sets,
 * MC 26.4 blockstates/items/loot tables/recipes, and 100% EN/IT lang fragment parity.
 */
class GothicDecorV3Test {

    private static final List<String> GOTHIC_TEXTURES = List.of(
            "gothic_rose_stained_glass",
            "gothic_violet_stained_glass",
            "gothic_obsidian_carved",
            "gothic_gilded_iron",
            "gothic_crimson_glow",
            "gothic_amethyst_glow",
            "gothic_wax_candle"
    );

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        modRoot = cursor;
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
        fragmentsDir = modRoot.resolve("src/test/resources/_fragments");
    }

    @Test
    void all8GothicBlocksRegisterCleanlyWithWaterloggingOcclusionAndLightContracts() throws Exception {
        assertEquals(8, ModGothicDecorV3.GOTHIC_DECOR_BLOCK_IDS.size());

        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        Set<String> unique = new HashSet<>();
        for (String id : ModGothicDecorV3.GOTHIC_DECOR_BLOCK_IDS) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid path: " + id);
            assertTrue(unique.add(id), "Duplicate gothic block ID: " + id);
            assertFalse(v1Ids.contains(id), "Collides with v1 canonical ID: " + id);
            assertTrue(ModIdsV2.BLOCK_IDS.contains(id), "Expected wired into ModIdsV2.BLOCK_IDS: " + id);
        }

        // Exercise standalone register(DeferredRegister.Blocks, DeferredRegister.Items)
        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModGothicDecorV3.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModGothicDecorV3.MOD_ID);
        ModGothicDecorV3.RegisteredGothicDecor reg = ModGothicDecorV3.register(blocks, items);
        assertEquals(8, reg.blocks().size());
        assertEquals(8, reg.items().size());
        assertEquals(8, blocks.getEntries().size());
        assertEquals(8, items.getEntries().size());
        assertEquals(reg, ModGothicDecorV3.getRegistered());

        // Light level constants
        assertEquals(4, GothicStainedGlassWindowBlock.LIGHT_LEVEL);
        assertEquals(15, ModGothicDecorV3.CHANDELIER_LIGHT_LEVEL);
        assertEquals(14, ModGothicDecorV3.BRAZIER_LIGHT_LEVEL);
        assertEquals(14, ModGothicDecorV3.CANDELABRA_LIGHT_LEVEL);

        // Every custom block class implements SimpleWaterloggedBlock and disables light occlusion
        for (Class<?> cls : List.of(
                GothicStainedGlassWindowBlock.class,
                GothicCrystalFixtureBlock.class,
                GothicFacingDecorBlock.class
        )) {
            assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement SimpleWaterloggedBlock");
            assertEquals(VoxelShape.class, cls.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override getOcclusionShape");
            assertEquals(boolean.class, cls.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType(),
                    cls.getSimpleName() + " must override useShapeForLightOcclusion");
        }
    }

    @Test
    void all8ModelsHaveSculptedElementsValidTexturesZeroZFightingAndMc264BlockstatesAndItems() throws IOException {
        for (String id : ModGothicDecorV3.GOTHIC_DECOR_BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            Path mbPath = assetsRoot.resolve("models/block/" + id + ".json");
            Path miPath = assetsRoot.resolve("models/item/" + id + ".json");
            Path itPath = assetsRoot.resolve("items/" + id + ".json");
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            Path recPath = dataRoot.resolve("recipe/v61_gothic_" + id + ".json");

            for (Path p : List.of(bsPath, mbPath, miPath, itPath, lootPath, recPath)) {
                assertTrue(Files.isRegularFile(p), "Missing file: " + p);
                assertNoBom(p);
            }

            // Block model elements + texture resolution + zero coplanar Z-fighting
            JsonObject model = parseObject(mbPath);
            JsonObject textures = model.getAsJsonObject("textures");
            assertNotNull(textures, "Missing textures in " + id);
            for (Map.Entry<String, JsonElement> entry : textures.entrySet()) {
                String ref = entry.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:block/"), "Unexpected texture ref: " + ref);
                String stem = ref.substring("latexcraft:block/".length());
                assertTrue(Files.isRegularFile(assetsRoot.resolve("textures/block/" + stem + ".png")),
                        "Missing texture PNG for " + id + ": " + stem);
            }

            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements, "Missing elements in " + id);
            assertTrue(elements.size() >= 11 && elements.size() <= 32,
                    "Expected rich sculpted 3D element count [11..32] for " + id + ", got " + elements.size());
            assertZeroCoplanarZFighting(id, elements);

            // Stained glass windows must declare translucent render_type
            if (id.endsWith("_stained_glass_window")) {
                assertEquals("translucent", model.get("render_type").getAsString(),
                        "Stained glass window must use translucent render_type: " + id);
            }

            // MC 26.4 items/<id>.json & models/item/<id>.json
            JsonObject itemDef = parseObject(itPath);
            assertEquals("latexcraft:item/" + id,
                    itemDef.getAsJsonObject("model").get("model").getAsString());
            assertEquals("latexcraft:block/" + id, parseObject(miPath).get("parent").getAsString());

            // MC 26.4 loot table (singular 'condition', drops self)
            String lootRaw = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(lootRaw.contains("\"conditions\""), "MC 26.4 loot uses singular 'condition': " + id);
            assertTrue(lootRaw.contains("\"latexcraft:" + id + "\""), "Loot table must drop self: " + id);

            // Crafting recipe result matches block ID
            JsonObject recipe = parseObject(recPath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }
    }

    @Test
    void all7GothicLabPbrTextureSetsPassStudioNormalsAndSatinSpecularBounds() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : GOTHIC_TEXTURES) {
            Path diffP = texDir.resolve(stem + ".png");
            Path normP = texDir.resolve(stem + "_n.png");
            Path specP = texDir.resolve(stem + "_s.png");
            assertTrue(Files.isRegularFile(diffP), "Missing diffuse: " + stem);
            assertTrue(Files.isRegularFile(normP), "Missing LabPBR _n: " + stem);
            assertTrue(Files.isRegularFile(specP), "Missing LabPBR _s: " + stem);

            BufferedImage diff = ImageIO.read(diffP.toFile());
            BufferedImage norm = ImageIO.read(normP.toFile());
            BufferedImage spec = ImageIO.read(specP.toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            // Calm normal map bounds (R,G in [104..152], std <= 10.0, B >= 215, A >= 190)
            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            int n = 64 * 64;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int nArg = norm.getRGB(x, y);
                    int na = (nArg >>> 24) & 0xFF;
                    int nr = (nArg >>> 16) & 0xFF;
                    int ng = (nArg >>> 8) & 0xFF;
                    int nb = nArg & 0xFF;
                    assertTrue(nr >= 104 && nr <= 152, stem + "_n R out of calm bounds: " + nr);
                    assertTrue(ng >= 104 && ng <= 152, stem + "_n G out of calm bounds: " + ng);
                    assertTrue(nb >= 215, stem + "_n AO blue too low: " + nb);
                    assertTrue(na >= 190, stem + "_n POM height alpha too low: " + na);
                    sumR += nr;
                    sumG += ng;
                    sumR2 += (double) nr * nr;
                    sumG2 += (double) ng * ng;

                    int sArg = spec.getRGB(x, y);
                    int sa = (sArg >>> 24) & 0xFF;
                    int sr = (sArg >>> 16) & 0xFF;
                    int sg = (sArg >>> 8) & 0xFF;
                    assertTrue(sa >= 160, stem + "_s alpha too low: " + sa);
                    if (sg >= 230) {
                        assertTrue(sr <= 185, stem + "_s metallic smoothness exceeds satin cap 185: " + sr);
                    }
                }
            }
            double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
            double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
            assertTrue(stdR <= 10.0 && stdG <= 10.0,
                    stem + "_n std exceeds 10.0: (" + stdR + ", " + stdG + ")");
        }
    }

    @Test
    void langFragmentHas100PercentEnItParityAndZeroBom() throws IOException {
        Path fragPath = fragmentsDir.resolve("_v61_gothic_lang.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing lang fragment: " + fragPath);
        assertNoBom(fragPath);

        JsonObject root = parseObject(fragPath);
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang fragment keys must match 100%");
        assertEquals(8, en.size(), "Expected exactly 8 gothic block lang keys");

        for (String id : ModGothicDecorV3.GOTHIC_DECOR_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN key: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT key: " + key);
            assertFalse(en.get(key).getAsString().equals(it.get(key).getAsString()),
                    "IT translation must be idiomatic Italian, not EN duplicate: " + key);
        }
    }

    private static void assertZeroCoplanarZFighting(String modelName, JsonArray elements) {
        for (int i = 0; i < elements.size(); i++) {
            JsonObject a = elements.get(i).getAsJsonObject();
            if (a.has("rotation")) {
                continue;
            }
            float[] af = vec3(a.getAsJsonArray("from"));
            float[] at = vec3(a.getAsJsonArray("to"));
            for (int j = i + 1; j < elements.size(); j++) {
                JsonObject b = elements.get(j).getAsJsonObject();
                if (b.has("rotation")) {
                    continue;
                }
                float[] bf = vec3(b.getAsJsonArray("from"));
                float[] bt = vec3(b.getAsJsonArray("to"));
                for (int axis = 0; axis < 3; axis++) {
                    int o1 = (axis + 1) % 3;
                    int o2 = (axis + 2) % 3;
                    float ov1 = Math.min(at[o1], bt[o1]) - Math.max(af[o1], bf[o1]);
                    float ov2 = Math.min(at[o2], bt[o2]) - Math.max(af[o2], bf[o2]);
                    if (ov1 > 0.02f && ov2 > 0.02f) {
                        assertFalse(Math.abs(af[axis] - bf[axis]) < 0.05f,
                                modelName + ": coplanar MIN Z-fighting between elems " + i + " & " + j + " axis " + axis);
                        assertFalse(Math.abs(at[axis] - bt[axis]) < 0.05f,
                                modelName + ": coplanar MAX Z-fighting between elems " + i + " & " + j + " axis " + axis);
                    }
                }
            }
        }
    }

    private static float[] vec3(JsonArray arr) {
        return new float[]{arr.get(0).getAsFloat(), arr.get(1).getAsFloat(), arr.get(2).getAsFloat()};
    }

    private static JsonObject parseObject(Path path) throws IOException {
        return JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }
}
