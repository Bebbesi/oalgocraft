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
import com.latexcraft.v2.decor.InteractiveDecorV6Block.DecorKind;
import com.latexcraft.v2.decor.InteractiveDecorV6Block.JukeboxTrack;
import com.latexcraft.v2.decor.InteractiveDecorV6Block.MonitorScreen;
import com.latexcraft.v2.decor.InteractiveDecorV6Block.PrismLampColor;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Method;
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
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.entity.decoration.painting.PaintingVariant;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive Wave {@code v1.0.64} verification suite for:
 * <ol>
 *   <li>8 Original MC 26.4 Latex Dimension Painting Variants ({@code painting_variant/*.json},
 *       {@code textures/painting/*.png}, {@code tags/painting_variant/placeable.json}).</li>
 *   <li>8 Sculpted 3D Interactive Luxury/Lab/Gothic Decor Blocks ({@link ModInteractiveDecorV6},
 *       {@link InteractiveDecorV6Block}), 0-Z-fight 3D models, Studio LabPBR 1.3 textures,
 *       MC 26.4 singular loot tables, collision-free recipes, and EN/IT lang fragment parity.</li>
 * </ol>
 */
class InteractiveDecorAndPaintingsV6Test {

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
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
    void allEightPaintingVariantsRoundtripNativeMc264CodecWithValidCanvasesAndPlaceableTag() throws IOException {
        List<String> expectedIds = ModInteractiveDecorV6.PAINTING_VARIANT_IDS;
        assertEquals(8, expectedIds.size(), "Expected exactly 8 v1.0.64 Latex Dimension painting variants");

        Path variantDir = dataRoot.resolve("painting_variant");
        Path paintingTexDir = assetsRoot.resolve("textures/painting");
        Path tagPath = resourcesRoot.resolve("data/minecraft/tags/painting_variant/placeable.json");

        assertTrue(Files.isRegularFile(tagPath), "Missing minecraft placeable painting_variant tag");
        assertNoBom(tagPath);
        JsonObject tagJson = parseObject(tagPath);
        assertFalse(tagJson.get("replace").getAsBoolean(), "placeable.json must use \"replace\": false");
        Set<String> tagValues = new HashSet<>();
        for (JsonElement el : tagJson.getAsJsonArray("values")) {
            assertTrue(tagValues.add(el.getAsString()), "Duplicate entry in placeable.json: " + el);
        }

        for (String id : expectedIds) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid painting ID: " + id);
            assertTrue(tagValues.contains("latexcraft:" + id),
                    "Painting missing from #minecraft:placeable tag: " + id);

            Path jsonPath = variantDir.resolve(id + ".json");
            assertTrue(Files.isRegularFile(jsonPath), "Missing painting_variant JSON: " + id);
            assertNoBom(jsonPath);
            JsonObject raw = parseObject(jsonPath);

            // Roundtrip parse + encode against MC 26.4 native PaintingVariant.DIRECT_CODEC
            DataResult<PaintingVariant> parsed = PaintingVariant.DIRECT_CODEC.parse(JsonOps.INSTANCE, raw);
            assertTrue(parsed.result().isPresent(),
                    "PaintingVariant.DIRECT_CODEC rejected " + id + ": " + parsed.error());
            PaintingVariant variant = parsed.result().orElseThrow();
            assertEquals("latexcraft:" + id, variant.assetId().toString(),
                    "asset_id must match latexcraft:" + id);
            assertTrue(variant.width() >= 1 && variant.width() <= 4,
                    "Invalid painting width for " + id + ": " + variant.width());
            assertTrue(variant.height() >= 1 && variant.height() <= 4,
                    "Invalid painting height for " + id + ": " + variant.height());
            assertTrue(variant.title().isPresent(), "Painting missing title: " + id);
            assertTrue(variant.author().isPresent(), "Painting missing author: " + id);

            DataResult<JsonElement> encoded = PaintingVariant.DIRECT_CODEC.encodeStart(JsonOps.INSTANCE, variant);
            assertTrue(encoded.result().isPresent(), "PaintingVariant re-encode failed for " + id);

            // Verify crisp pixel-art canvas PNG matches exact width:height ratio & rich painterly detail
            Path pngPath = paintingTexDir.resolve(id + ".png");
            assertTrue(Files.isRegularFile(pngPath), "Missing painting canvas PNG: " + pngPath);
            BufferedImage img = ImageIO.read(pngPath.toFile());
            assertNotNull(img, "Unreadable painting PNG: " + pngPath);
            assertEquals(variant.width() * 32, img.getWidth(),
                    id + ".png width must be 32 * blockWidth");
            assertEquals(variant.height() * 32, img.getHeight(),
                    id + ".png height must be 32 * blockHeight");

            double sum = 0.0, sum2 = 0.0;
            int total = img.getWidth() * img.getHeight();
            for (int y = 0; y < img.getHeight(); y++) {
                for (int x = 0; x < img.getWidth(); x++) {
                    int argb = img.getRGB(x, y);
                    assertEquals(255, (argb >>> 24) & 0xFF,
                            "Painting canvas must be 100% opaque: " + id);
                    double luma = 0.299 * ((argb >>> 16) & 0xFF)
                            + 0.587 * ((argb >>> 8) & 0xFF)
                            + 0.114 * (argb & 0xFF);
                    sum += luma;
                    sum2 += luma * luma;
                }
            }
            double mean = sum / total;
            double std = Math.sqrt(Math.max(0.0, (sum2 / total) - mean * mean));
            assertTrue(std >= 30.0,
                    "Painting " + id + " looks too flat (luma std=" + std + " < 30.0)");
        }
    }

    @Test
    void allEightInteractiveDecorBlocksExposeStandaloneRegistrationServerSafetyAndPureLogic() throws Exception {
        List<String> ids = ModInteractiveDecorV6.REGISTERED_BLOCK_IDS;
        assertEquals(8, ids.size(), "Expected exactly 8 v1.0.64 interactive decor block IDs");
        assertEquals(8, new HashSet<>(ids).size(), "Duplicate v1.0.64 block IDs");
        for (String id : ids) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid block ID: " + id);
            assertTrue(ModInteractiveDecorV6.PEAK_LIGHT_LEVELS.containsKey(id),
                    "Missing PEAK_LIGHT_LEVELS entry: " + id);
        }

        // Dedicated-server side safety & zero-GC static particle invariants on Java sources
        Path decorJavaDir = modRoot.resolve("src/main/java/com/latexcraft/v2/decor");
        for (String javaFile : List.of("ModInteractiveDecorV6.java", "InteractiveDecorV6Block.java")) {
            Path p = decorJavaDir.resolve(javaFile);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."),
                    javaFile + " must NEVER import or reference net.minecraft.client.*");
            assertFalse(src.contains("com.mojang.blaze3d."),
                    javaFile + " must NEVER import or reference com.mojang.blaze3d.*");
        }
        String blockSrc = Files.readString(decorJavaDir.resolve("InteractiveDecorV6Block.java"), StandardCharsets.UTF_8);
        int animateIdx = blockSrc.indexOf("public void animateTick");
        assertTrue(animateIdx > 0, "InteractiveDecorV6Block must implement animateTick");
        assertFalse(blockSrc.substring(animateIdx).contains("new DustParticleOptions"),
                "animateTick must NEVER allocate DustParticleOptions per tick");

        // Waterlogging, non-occlusion & enchanting power API signatures
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(InteractiveDecorV6Block.class),
                "InteractiveDecorV6Block must implement SimpleWaterloggedBlock");
        assertEquals(VoxelShape.class,
                InteractiveDecorV6Block.class.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
        assertEquals(boolean.class,
                InteractiveDecorV6Block.class.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());
        Method enchantMethod = InteractiveDecorV6Block.class.getDeclaredMethod(
                "getEnchantPowerBonus", BlockState.class, BlockGetter.class, BlockPos.class);
        assertEquals(float.class, enchantMethod.getReturnType());
        assertEquals(2.0F, InteractiveDecorV6Block.ARCHIVE_ENCHANT_POWER_BONUS);

        // Pure mode cycling, dynamic light levels, and redstone comparator signals for all 8 kinds
        assertEquals(8, DecorKind.values().length);
        for (DecorKind kind : DecorKind.values()) {
            int cur = kind.defaultMode();
            for (int step = 0; step < kind.modeCount(); step++) {
                int light = InteractiveDecorV6Block.computeLightLevel(kind, cur);
                int comp = InteractiveDecorV6Block.computeComparatorSignal(kind, cur);
                assertTrue(light >= 0 && light <= 15, kind + " light out of [0..15]: " + light);
                assertTrue(comp >= 0 && comp <= 15, kind + " comparator out of [0..15]: " + comp);
                cur = InteractiveDecorV6Block.nextMode(kind, cur);
            }
            assertEquals(kind.defaultMode(), cur, kind + " mode cycle must return cleanly to defaultMode");
        }

        // Key interactive behaviors
        assertEquals(0, InteractiveDecorV6Block.computeLightLevel(DecorKind.OBSIDIAN_FIREPLACE_HEARTH, 0));
        assertEquals(15, InteractiveDecorV6Block.computeLightLevel(DecorKind.OBSIDIAN_FIREPLACE_HEARTH, 1));
        assertEquals(15, InteractiveDecorV6Block.computeLightLevel(DecorKind.CRYSTAL_PRISM_LAMP, 0));
        assertEquals(15, InteractiveDecorV6Block.computeLightLevel(DecorKind.CRYSTAL_PRISM_LAMP, 3));
        assertEquals(4, PrismLampColor.values().length);
        assertEquals(5, JukeboxTrack.values().length);
        assertEquals(4, MonitorScreen.values().length);
        assertEquals("block.latexcraft.gilded_bookshelf_archive.excerpt.4",
                InteractiveDecorV6Block.archiveExcerptKey(4));

        // Verify all 9 VoxelShape box tables rotate validly across all 4 horizontal facings
        for (List<BoxBounds> boxes : List.of(
                ModInteractiveDecorV6.VELVET_CANOPY_BED_BOXES,
                ModInteractiveDecorV6.CHROME_JUKEBOX_CONSOLE_BOXES,
                ModInteractiveDecorV6.OBSIDIAN_FIREPLACE_HEARTH_BOXES,
                ModInteractiveDecorV6.CRYSTAL_PRISM_LAMP_BOXES,
                ModInteractiveDecorV6.LATEX_FOUNTAIN_BASIN_BOXES,
                ModInteractiveDecorV6.GILDED_BOOKSHELF_ARCHIVE_BOXES,
                ModInteractiveDecorV6.CHROME_OBSERVATION_MONITOR_BOXES,
                ModInteractiveDecorV6.HANGING_VELVET_DRAPE_OPEN_BOXES,
                ModInteractiveDecorV6.HANGING_VELVET_DRAPE_CLOSED_BOXES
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
    void allModelsBlockstatesItemsLootRecipesAndLabPbrTexturesAreCompleteAndZeroZFight() throws IOException {
        Set<String> referencedModels = new HashSet<>();
        Set<String> referencedTextures = new HashSet<>();

        for (String id : ModInteractiveDecorV6.REGISTERED_BLOCK_IDS) {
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
            Path recipePath = dataRoot.resolve("recipe/v64_" + id + ".json");
            assertTrue(Files.isRegularFile(recipePath), "Missing survival recipe: v64_" + id);
            assertNoBom(recipePath);
            JsonObject recipe = parseObject(recipePath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // 5. Verify all 19 sculpted 3D block models: <= 36 elements, [0..16] bounds, 0 overlaps, 0 coplanar Z-fighting
        assertEquals(19, referencedModels.size(), "Expected all 19 v64 3D block model variants referenced");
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

        // 6. Verify all 18 Studio LabPBR 1.3 texture triplets (diffuse + _n + _s)
        assertEquals(18, referencedTextures.size(), "Expected all 18 v64_decor_* texture triplets used");
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : referencedTextures) {
            assertTrue(stem.startsWith("v64_decor_"), "Expected disjoint v64_decor_ prefix: " + stem);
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
                    assertEquals(255, dA, stem + " expected opaque texture");
                    assertTrue(nA >= 192 && nB >= 218, stem + "_n AO/POM out of Studio range");
                    assertTrue(sA >= 1, stem + "_s alpha=0 invalid");
                    if (sG >= 230) {
                        assertTrue(sR <= 210 && sG <= 254, stem + "_s metal out of Studio bounds");
                    }
                }
            }
        }

        // 7. Zero shaped recipe collisions against all existing latexcraft recipes
        Set<String> signatures = new HashSet<>();
        try (Stream<Path> walk = Files.list(dataRoot.resolve("recipe"))) {
            for (Path rp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).toList()) {
                JsonObject r = parseObject(rp);
                if (!"minecraft:crafting_shaped".equals(r.get("type").getAsString())) {
                    continue;
                }
                String sig = canonicalShapedSignature(r);
                if (rp.getFileName().toString().startsWith("v64_")) {
                    assertTrue(signatures.add(sig), "Recipe collision detected for " + rp.getFileName());
                } else {
                    signatures.add(sig);
                }
            }
        }
    }

    @Test
    void langFragmentHasExactEnItParityNaturalItalianAndZeroCollisionWithSharedLang() throws IOException {
        Path fragPath = testFragmentsRoot.resolve("_v64_decor_v6_lang.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing _v64_decor_v6_lang.json fragment");
        assertNoBom(fragPath);

        JsonObject frag = parseObject(fragPath);
        JsonObject en = frag.getAsJsonObject("en_us");
        JsonObject it = frag.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch in _v64_decor_v6_lang.json");
        assertTrue(en.size() >= 50, "Expected rich EN/IT keys (>=50), found " + en.size());

        JsonObject sharedEn = parseObject(assetsRoot.resolve("lang/en_us.json"));
        JsonObject sharedIt = parseObject(assetsRoot.resolve("lang/it_it.json"));

        for (String key : en.keySet()) {
            assertTrue(sharedEn.has(key) && sharedIt.has(key), "Expected folded fragment key in shared lang: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank translation for " + key);
            assertFalse(enVal.equals(itVal), "IT translation identical to EN for " + key);
            assertNoBarePercent(enVal, key + " [en]");
            assertNoBarePercent(itVal, key + " [it]");
        }

        for (String id : ModInteractiveDecorV6.REGISTERED_BLOCK_IDS) {
            assertTrue(en.has("block.latexcraft." + id), "Missing EN block key: " + id);
        }
        for (String pid : ModInteractiveDecorV6.PAINTING_VARIANT_IDS) {
            assertTrue(en.has("painting.latexcraft." + pid + ".title"), "Missing painting title: " + pid);
            assertTrue(en.has("painting.latexcraft." + pid + ".author"), "Missing painting author: " + pid);
        }
    }

    private static String canonicalShapedSignature(JsonObject r) {
        JsonArray pat = r.getAsJsonArray("pattern");
        JsonObject key = r.getAsJsonObject("key");
        StringBuilder sb = new StringBuilder();
        for (JsonElement rowEl : pat) {
            String row = rowEl.getAsString();
            for (int i = 0; i < row.length(); i++) {
                char ch = row.charAt(i);
                String k = String.valueOf(ch);
                sb.append(key.has(k) ? key.get(k).toString() : ".").append('|');
            }
            sb.append('/');
        }
        return sb.toString();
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
