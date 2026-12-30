package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.DecorV8Block.ConsoleChannel;
import com.latexcraft.v2.decor.DecorV8Block.DecorKind;
import com.latexcraft.v2.decor.DecorV8Block.GlobeAlignment;
import com.latexcraft.v2.decor.DecorV8Block.PipeOrganChord;
import com.latexcraft.v2.decor.DecorV8Block.SpecimenPreset;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.core.Direction;
import net.minecraft.world.entity.decoration.painting.PaintingVariant;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive Wave {@code v1.0.66} ("The Grand Sovereign Apotheosis") verification suite for:
 * <ol>
 *   <li>+4 Original MC 26.4 Latex Dimension Painting Variants (12 total across v64 + v66)
 *       verified against {@link PaintingVariant#DIRECT_CODEC}, 32px/block opaque painterly canvases,
 *       and conflict-free {@code _v66_paintings_tag_fragment.json}.</li>
 *   <li>10 Sculpted 3D Luxury, Cathedral, &amp; Laboratory Decor Blocks ({@link ModDecorV8},
 *       {@link DecorV8Block}), zero-Z-fight 3D models, Studio LabPBR 1.3 textures, singular MC 26.4
 *       block loot tables, collision-free recipes, and EN/IT lang fragment parity.</li>
 * </ol>
 */
class DecorV8AndPaintingsTest {

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );

    private static final Map<String, int[]> EXPECTED_PAINTING_DIMS = Map.of(
            "eclipse_archon_monolith", new int[]{3, 3},
            "velvet_hydra_depths", new int[]{4, 2},
            "amethyst_fox_moonlight", new int[]{2, 2},
            "floating_citadel_spires", new int[]{2, 3}
    );

    private static Path modRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testFragmentsRoot;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        modRoot = candidate;
        resourcesRoot = modRoot.resolve("src/main/resources");
        assetsRoot = resourcesRoot.resolve("assets/latexcraft");
        dataRoot = resourcesRoot.resolve("data/latexcraft");
        testFragmentsRoot = modRoot.resolve("src/test/resources/_fragments");
    }

    @Test
    void allFourNewPaintingVariantsPassDirectCodecHaveRichCanvasesAndTagFragmentReaching12Total() throws IOException {
        List<String> newIds = ModDecorV8.PAINTING_VARIANT_IDS;
        assertEquals(4, newIds.size(), "Expected exactly 4 new v1.0.66 painting variants");

        Path variantDir = dataRoot.resolve("painting_variant");
        try (Stream<Path> walk = Files.list(variantDir)) {
            long totalVariants = walk.filter(p -> p.getFileName().toString().endsWith(".json")).count();
            assertTrue(totalVariants >= 12, "Expected >= 12 total Latex Dimension paintings, found " + totalVariants);
        }

        // Verify conflict-free tag fragment in src/test/resources/_fragments/
        Path tagFragPath = testFragmentsRoot.resolve("_v66_paintings_tag_fragment.json");
        assertTrue(Files.isRegularFile(tagFragPath), "Missing _v66_paintings_tag_fragment.json");
        assertNoBom(tagFragPath);
        JsonObject tagFrag = parseObject(tagFragPath);
        assertFalse(tagFrag.get("replace").getAsBoolean(), "Tag fragment must set \"replace\": false");
        Set<String> fragVals = new HashSet<>();
        for (JsonElement el : tagFrag.getAsJsonArray("values")) {
            assertTrue(fragVals.add(el.getAsString()), "Duplicate tag fragment value: " + el);
        }
        assertEquals(4, fragVals.size());

        Path paintingTexDir = assetsRoot.resolve("textures/painting");
        for (String id : newIds) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid painting ID: " + id);
            assertTrue(fragVals.contains("latexcraft:" + id),
                    "Painting missing from _v66_paintings_tag_fragment.json: " + id);

            Path jsonPath = variantDir.resolve(id + ".json");
            assertTrue(Files.isRegularFile(jsonPath), "Missing painting_variant JSON: " + id);
            assertNoBom(jsonPath);
            JsonObject raw = parseObject(jsonPath);

            // Roundtrip parse + re-encode via native MC 26.4 PaintingVariant.DIRECT_CODEC
            DataResult<PaintingVariant> parsed = PaintingVariant.DIRECT_CODEC.parse(JsonOps.INSTANCE, raw);
            assertTrue(parsed.result().isPresent(),
                    "PaintingVariant.DIRECT_CODEC rejected " + id + ": " + parsed.error());
            PaintingVariant variant = parsed.result().orElseThrow();
            assertEquals("latexcraft:" + id, variant.assetId().toString());
            int[] expDims = EXPECTED_PAINTING_DIMS.get(id);
            assertNotNull(expDims, "Unexpected painting id: " + id);
            assertEquals(expDims[0], variant.width(), id + " width mismatch");
            assertEquals(expDims[1], variant.height(), id + " height mismatch");
            assertTrue(variant.title().isPresent(), id + " missing title");
            assertTrue(variant.author().isPresent(), id + " missing author");

            DataResult<JsonElement> encoded = PaintingVariant.DIRECT_CODEC.encodeStart(JsonOps.INSTANCE, variant);
            assertTrue(encoded.result().isPresent(), "PaintingVariant re-encode failed for " + id);

            // Verify 32px/block opaque painterly PNG canvas
            Path pngPath = paintingTexDir.resolve(id + ".png");
            assertTrue(Files.isRegularFile(pngPath), "Missing painting canvas PNG: " + pngPath);
            BufferedImage img = ImageIO.read(pngPath.toFile());
            assertNotNull(img, "Unreadable painting PNG: " + pngPath);
            assertEquals(variant.width() * 32, img.getWidth(), id + ".png width must be 32 * width");
            assertEquals(variant.height() * 32, img.getHeight(), id + ".png height must be 32 * height");

            double sum = 0.0, sum2 = 0.0;
            int total = img.getWidth() * img.getHeight();
            for (int y = 0; y < img.getHeight(); y++) {
                for (int x = 0; x < img.getWidth(); x++) {
                    int argb = img.getRGB(x, y);
                    assertEquals(255, (argb >>> 24) & 0xFF, id + " canvas must be 100% opaque");
                    double luma = 0.299 * ((argb >>> 16) & 0xFF)
                            + 0.587 * ((argb >>> 8) & 0xFF)
                            + 0.114 * (argb & 0xFF);
                    sum += luma;
                    sum2 += luma * luma;
                }
            }
            double mean = sum / total;
            double std = Math.sqrt(Math.max(0.0, (sum2 / total) - mean * mean));
            assertTrue(std >= 30.0, id + " canvas looks too flat (luma std=" + std + " < 30.0)");
        }
    }

    @Test
    void allTenDecorV8BlocksRegisterCleanlyWithExactLightLevelsServerSafetyAndZeroGcLogic() throws Exception {
        List<String> ids = ModDecorV8.REGISTERED_BLOCK_IDS;
        assertEquals(10, ids.size(), "Expected exactly 10 Wave v1.0.66 decor block IDs");
        assertEquals(10, new HashSet<>(ids).size(), "Duplicate Wave v1.0.66 decor block IDs");
        for (String id : ids) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid block ID: " + id);
            assertTrue(ModDecorV8.PEAK_LIGHT_LEVELS.containsKey(id), "Missing PEAK_LIGHT_LEVELS entry: " + id);
        }

        // Verify standalone DeferredRegister registration
        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModDecorV8.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModDecorV8.MOD_ID);
        ModDecorV8.RegisteredDecorV8 reg = ModDecorV8.register(blocks, items);
        assertNotNull(reg);
        assertEquals(reg, ModDecorV8.getRegistered());
        assertEquals(10, reg.blocksAsList().size());
        assertEquals(10, reg.itemsAsList().size());

        // Dedicated-server safety & zero-GC particle invariants
        Path decorJavaDir = modRoot.resolve("src/main/java/com/latexcraft/v2/decor");
        for (String javaFile : List.of("ModDecorV8.java", "DecorV8Block.java")) {
            Path p = decorJavaDir.resolve(javaFile);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."),
                    javaFile + " must NEVER import or reference net.minecraft.client.*");
            assertFalse(src.contains("com.mojang.blaze3d."),
                    javaFile + " must NEVER import or reference com.mojang.blaze3d.*");
        }
        String blockSrc = Files.readString(decorJavaDir.resolve("DecorV8Block.java"), StandardCharsets.UTF_8);
        int animateIdx = blockSrc.indexOf("public void animateTick");
        assertTrue(animateIdx > 0, "DecorV8Block must implement animateTick");
        assertFalse(blockSrc.substring(animateIdx).contains("new DustParticleOptions"),
                "animateTick must NEVER allocate DustParticleOptions per tick");

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(DecorV8Block.class));
        assertEquals(VoxelShape.class,
                DecorV8Block.class.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
        assertEquals(boolean.class,
                DecorV8Block.class.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());

        // Exact requested light levels & interactive enums
        assertEquals(12, DecorV8Block.computeLightLevel(DecorKind.AMETHYST_CRYSTAL_GLOBE, 0));
        assertEquals(14, DecorV8Block.computeLightLevel(DecorKind.GILDED_WALL_SCONCE, 1));
        assertEquals(0, DecorV8Block.computeLightLevel(DecorKind.GILDED_WALL_SCONCE, 0));
        assertEquals(8, DecorV8Block.computeLightLevel(DecorKind.BIOLUMINESCENT_BONSAI_POT, 0));
        assertEquals(5, PipeOrganChord.values().length);
        assertEquals(3, GlobeAlignment.values().length);
        assertEquals(4, SpecimenPreset.values().length);
        assertEquals(4, ConsoleChannel.values().length);

        assertEquals(10, DecorKind.values().length);
        for (DecorKind kind : DecorKind.values()) {
            int cur = kind.defaultMode();
            for (int step = 0; step < kind.modeCount(); step++) {
                int light = DecorV8Block.computeLightLevel(kind, cur);
                int comp = DecorV8Block.computeComparatorSignal(kind, cur);
                assertTrue(light >= 0 && light <= 15, kind + " light out of [0..15]: " + light);
                assertTrue(comp >= 0 && comp <= 15, kind + " comparator out of [0..15]: " + comp);
                cur = DecorV8Block.nextMode(kind, cur);
            }
            assertEquals(kind.defaultMode(), cur, kind + " mode cycle must return cleanly to defaultMode");
        }

        // Verify all 10 VoxelShape tables rotate cleanly across all 4 horizontal directions
        for (List<BoxBounds> boxes : List.of(
                ModDecorV8.OBSIDIAN_PIPE_ORGAN_BOXES,
                ModDecorV8.VELVET_ROYAL_RUG_CARPET_BOXES,
                ModDecorV8.AMETHYST_CRYSTAL_GLOBE_BOXES,
                ModDecorV8.CHROME_SPECIMEN_DISPLAY_CASE_BOXES,
                ModDecorV8.GILDED_WALL_SCONCE_BOXES,
                ModDecorV8.OBSIDIAN_ARCHED_WINDOW_FRAME_BOXES,
                ModDecorV8.BIOLUMINESCENT_BONSAI_POT_BOXES,
                ModDecorV8.VELVET_CUSHION_OTTOMAN_BOXES,
                ModDecorV8.CHROME_CONTROL_CONSOLE_DESK_BOXES,
                ModDecorV8.ROSE_QUARTZ_PEDESTAL_TABLE_BOXES
        )) {
            assertFalse(boxes.isEmpty());
            for (Direction dir : List.of(Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST)) {
                for (BoxBounds b : boxes) {
                    assertNotNull(b.rotateFromNorth(dir));
                }
            }
        }
    }

    @Test
    void allModelsBlockstatesItemsLootRecipesAndLabPbr13TexturesPassStrictZeroZFightInvariants() throws IOException {
        Set<String> referencedModels = new HashSet<>();
        Set<String> referencedTextures = new HashSet<>();

        for (String id : ModDecorV8.REGISTERED_BLOCK_IDS) {
            // 1. Blockstate
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            assertNoBom(bsPath);
            JsonObject variants = parseObject(bsPath).getAsJsonObject("variants");
            assertNotNull(variants, "Blockstate missing variants: " + id);
            assertTrue(variants.size() >= 4, "Blockstate needs >=4 facing variants: " + id);
            for (Map.Entry<String, JsonElement> entry : variants.entrySet()) {
                String modelRef = entry.getValue().getAsJsonObject().get("model").getAsString();
                assertTrue(modelRef.startsWith("latexcraft:block/"), "Unexpected model ref: " + modelRef);
                referencedModels.add(modelRef.substring("latexcraft:block/".length()));
            }

            // 2. MC 26.4 items/<id>.json + calibrated 8-slot models/item/<id>.json
            Path itemDef = assetsRoot.resolve("items/" + id + ".json");
            assertTrue(Files.isRegularFile(itemDef), "Missing MC 26.4 items/" + id + ".json");
            assertNoBom(itemDef);
            JsonObject itemDefObj = parseObject(itemDef).getAsJsonObject("model");
            assertEquals("minecraft:model", itemDefObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, itemDefObj.get("model").getAsString());

            Path itemModel = assetsRoot.resolve("models/item/" + id + ".json");
            assertTrue(Files.isRegularFile(itemModel), "Missing models/item/" + id + ".json");
            assertNoBom(itemModel);
            JsonObject itemModelObj = parseObject(itemModel);
            String parentRef = itemModelObj.get("parent").getAsString();
            assertTrue(parentRef.startsWith("latexcraft:block/"));
            referencedModels.add(parentRef.substring("latexcraft:block/".length()));
            JsonObject display = itemModelObj.getAsJsonObject("display");
            assertNotNull(display, "Item model missing calibrated display: " + id);
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), "Item model " + id + " missing display slot: " + slot);
            }

            // 3. MC 26.4 singular block loot table
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + id);
            assertNoBom(lootPath);
            String lootRaw = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(lootRaw.contains("\"conditions\""), "Legacy plural 'conditions' in " + id);
            assertFalse(lootRaw.contains("\"functions\""), "Legacy plural 'functions' in " + id);
            assertFalse(lootRaw.contains("latex_tree_seeds"), "Boss seed leak in " + id);
            JsonObject loot = parseObject(lootPath);
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            JsonObject pool0 = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool0.has("condition"), "Loot pool missing singular 'condition': " + id);
            assertEquals("latexcraft:" + id,
                    pool0.getAsJsonArray("entries").get(0).getAsJsonObject().get("name").getAsString());

            // 4. Survival recipe
            Path recipePath = dataRoot.resolve("recipe/v66_" + id + ".json");
            assertTrue(Files.isRegularFile(recipePath), "Missing survival recipe: v66_" + id);
            assertNoBom(recipePath);
            JsonObject recipe = parseObject(recipePath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // 5. Verify all sculpted 3D block models: [8..36] elements, [0..16] bounds, 0 overlaps
        assertTrue(referencedModels.size() >= 15,
                "Expected >= 15 sculpted v66 block model variants, found " + referencedModels.size());
        for (String modelName : referencedModels) {
            Path mp = assetsRoot.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mp), "Missing block model: " + modelName);
            assertNoBom(mp);
            JsonObject mObj = parseObject(mp);
            JsonArray elements = mObj.getAsJsonArray("elements");
            assertNotNull(elements, "Block model missing elements: " + modelName);
            assertTrue(elements.size() >= 8 && elements.size() <= 36,
                    modelName + " element count out of [8..36]: " + elements.size());

            List<double[]> boxes = new ArrayList<>();
            for (JsonElement el : elements) {
                JsonObject o = el.getAsJsonObject();
                JsonArray f = o.getAsJsonArray("from");
                JsonArray t = o.getAsJsonArray("to");
                double[] b = {
                        f.get(0).getAsDouble(), f.get(1).getAsDouble(), f.get(2).getAsDouble(),
                        t.get(0).getAsDouble(), t.get(1).getAsDouble(), t.get(2).getAsDouble()
                };
                for (int ax = 0; ax < 3; ax++) {
                    assertTrue(b[ax] >= 0.0 && b[ax + 3] <= 16.0 && b[ax] < b[ax + 3],
                            modelName + " invalid box axis " + ax);
                }
                boxes.add(b);
            }
            for (int i = 0; i < boxes.size(); i++) {
                double[] a = boxes.get(i);
                for (int j = i + 1; j < boxes.size(); j++) {
                    double[] b = boxes.get(j);
                    double ox = Math.min(a[3], b[3]) - Math.max(a[0], b[0]);
                    double oy = Math.min(a[4], b[4]) - Math.max(a[1], b[1]);
                    double oz = Math.min(a[5], b[5]) - Math.max(a[2], b[2]);
                    assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4,
                            modelName + " has 3D overlap between elements " + i + " and " + j);
                }
            }

            JsonObject textures = mObj.getAsJsonObject("textures");
            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                if (ref.startsWith("latexcraft:block/")) {
                    referencedTextures.add(ref.substring("latexcraft:block/".length()));
                }
            }
        }

        // 6. Verify all Studio LabPBR 1.3 texture triplets (diffuse + _n + _s)
        assertEquals(14, referencedTextures.size(), "Expected all 14 v66_decor_* texture triplets used");
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : referencedTextures) {
            assertTrue(stem.startsWith("v66_decor_"), "Expected disjoint v66_decor_ prefix: " + stem);
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse: " + stem);
            assertNotNull(norm, "Missing _n: " + stem);
            assertNotNull(spec, "Missing _s: " + stem);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nB = nArgb & 0xFF;
                    if (dA < 255) {
                        assertEquals(255, sA, stem + " transparent pixel must have sA == 255");
                    }
                    assertTrue(nA >= 192 && nB >= 218, stem + "_n AO/POM out of Studio range");
                    assertTrue(sA >= 1, stem + "_s alpha=0 invalid");
                    if (sG >= 230) {
                        assertTrue(sR <= 210 && sG <= 254, stem + "_s metal out of Studio bounds");
                    }
                }
            }
        }
    }

    @Test
    void langFragmentHasExactEnItParityNaturalItalianAndZeroConflictsWithSharedLang() throws IOException {
        Path fragPath = testFragmentsRoot.resolve("_v66_decor_v8_lang.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing _v66_decor_v8_lang.json fragment");
        assertNoBom(fragPath);

        JsonObject frag = parseObject(fragPath);
        JsonObject en = frag.getAsJsonObject("en_us");
        JsonObject it = frag.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch in _v66_decor_v8_lang.json");
        assertTrue(en.size() >= 48, "Expected rich EN/IT keys (>=48), found " + en.size());

        JsonObject sharedEn = parseObject(assetsRoot.resolve("lang/en_us.json"));
        JsonObject sharedIt = parseObject(assetsRoot.resolve("lang/it_it.json"));

        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank translation for " + key);
            assertFalse(enVal.equals(itVal), "IT translation identical to EN for " + key);
            assertNoBarePercent(enVal, key + " [en]");
            assertNoBarePercent(itVal, key + " [it]");
            if (sharedEn.has(key)) {
                assertEquals(enVal, sharedEn.get(key).getAsString(), "Conflicting shared en_us value for " + key);
            }
            if (sharedIt.has(key)) {
                assertEquals(itVal, sharedIt.get(key).getAsString(), "Conflicting shared it_it value for " + key);
            }
        }

        for (String id : ModDecorV8.REGISTERED_BLOCK_IDS) {
            assertTrue(en.has("block.latexcraft." + id), "Missing EN block key: " + id);
        }
        for (String pid : ModDecorV8.PAINTING_VARIANT_IDS) {
            assertTrue(en.has("painting.latexcraft." + pid + ".title"), "Missing painting title: " + pid);
            assertTrue(en.has("painting.latexcraft." + pid + ".author"), "Missing painting author: " + pid);
        }
    }

    private static void assertNoBarePercent(String value, String label) {
        for (int i = 0; i < value.length(); i++) {
            if (value.charAt(i) == '%') {
                assertTrue(i + 1 < value.length() && (value.charAt(i + 1) == 's' || value.charAt(i + 1) == '%'),
                        "Unescaped bare '%' in " + label + ": " + value);
                i++;
            }
        }
    }

    private static JsonObject parseObject(Path path) throws IOException {
        return JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static void assertNoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
    }
}
