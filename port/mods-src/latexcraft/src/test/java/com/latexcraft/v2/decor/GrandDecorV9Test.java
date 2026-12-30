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
import com.latexcraft.v2.decor.GrandDecorV9Block.GrandKind;
import com.latexcraft.v2.decor.GrandDecorV9Block.GrateEnergyTint;
import com.latexcraft.v2.decor.GrandDecorV9Block.HologramProjection;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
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
import javax.imageio.ImageIO;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave {@code v1.0.67} ("The Eternal Sovereign Masterpiece") verification suite for the
 * 10 Final Grand Decorative, Lighting &amp; Display Blocks ({@link ModGrandDecorV9},
 * {@link GrandDecorV9Block}), covering:
 * <ul>
 *   <li>Standalone {@link DeferredRegister} registration, light levels (15, 10, 13, 11), 3-mode
 *       Hologram Globe cycle (Planet/Galaxy/Pantheon), 3-tint Floor Grate, zero-GC particles,
 *       and 100% dedicated-server isolation.</li>
 *   <li>Zero-Z-fighting 3D block models, multipart/variant blockstates, translucent stained-glass
 *       panes, calibrated 8-slot MC 26.4 items, and Studio LabPBR 1.3 textures ({@code dA < 255 -> sA == 255}).</li>
 *   <li>10 native MC 26.4 singular block loot tables, 10 zero-collision recipes, vanilla
 *       {@code fences}/{@code fence_gates} tags, and 100% EN/IT lang fragment parity.</li>
 * </ul>
 */
class GrandDecorV9Test {

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );

    private static Path modRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path dataMcRoot;
    private static Path testFragmentsRoot;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath().normalize();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        modRoot = candidate;
        resourcesRoot = modRoot.resolve("src/main/resources");
        assetsRoot = resourcesRoot.resolve("assets/latexcraft");
        dataLcRoot = resourcesRoot.resolve("data/latexcraft");
        dataMcRoot = resourcesRoot.resolve("data/minecraft");
        testFragmentsRoot = modRoot.resolve("src/test/resources/_fragments");
    }

    @Test
    void allTenGrandDecorV9BlocksRegisterCleanlyWithExactLightLevelsServerSafetyAndZeroGcLogic() throws Exception {
        List<String> ids = ModGrandDecorV9.REGISTERED_BLOCK_IDS;
        assertEquals(10, ids.size(), "Expected exactly 10 Wave v1.0.67 grand decor block IDs");
        assertEquals(10, new HashSet<>(ids).size(), "Duplicate Wave v1.0.67 block IDs");
        for (String id : ids) {
            assertTrue(ModIdsV2.isValidPath(id), "Invalid block ID: " + id);
            assertTrue(ModGrandDecorV9.PEAK_LIGHT_LEVELS.containsKey(id), "Missing PEAK_LIGHT_LEVELS: " + id);
        }

        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModGrandDecorV9.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModGrandDecorV9.MOD_ID);
        ModGrandDecorV9.RegisteredGrandDecorV9 reg = ModGrandDecorV9.register(blocks, items);
        assertNotNull(reg);
        assertEquals(reg, ModGrandDecorV9.getRegistered());
        assertEquals(10, reg.blocksAsList().size());
        assertEquals(10, reg.itemsAsList().size());

        // Dedicated-server safety & zero static entity/level leak caches
        Path decorDir = modRoot.resolve("src/main/java/com/latexcraft/v2/decor");
        for (String javaFile : List.of("ModGrandDecorV9.java", "GrandDecorV9Block.java")) {
            Path p = decorDir.resolve(javaFile);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), javaFile + " must NEVER reference net.minecraft.client.*");
            assertFalse(src.contains("com.mojang.blaze3d."), javaFile + " must NEVER reference com.mojang.blaze3d.*");
            assertFalse(src.contains("HashMap<") || src.contains("ConcurrentHashMap<"),
                    javaFile + " must not hold static mutable entity/level maps");
        }
        String blockSrc = Files.readString(decorDir.resolve("GrandDecorV9Block.java"), StandardCharsets.UTF_8);
        int animateIdx = blockSrc.indexOf("public void animateTick");
        assertTrue(animateIdx > 0, "GrandDecorV9Block must implement animateTick");
        assertFalse(blockSrc.substring(animateIdx).contains("new DustParticleOptions"),
                "animateTick must NEVER allocate DustParticleOptions per tick");

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(GrandDecorV9Block.class));
        assertEquals(VoxelShape.class,
                GrandDecorV9Block.class.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
        assertEquals(boolean.class,
                GrandDecorV9Block.class.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());

        // Exact mandated light levels
        assertEquals(15, GrandDecorV9Block.computeLightLevel(GrandKind.OBSIDIAN_ROSE_CHANDELIER_GRAND, 1));
        assertEquals(9, GrandDecorV9Block.computeLightLevel(GrandKind.OBSIDIAN_ROSE_CHANDELIER_GRAND, 0));
        assertEquals(10, GrandDecorV9Block.computeLightLevel(GrandKind.BIOLUMINESCENT_FLOOR_GRATE, 0));
        assertEquals(13, GrandDecorV9Block.computeLightLevel(GrandKind.CHROME_HOLOGRAM_GLOBE, 0));
        assertEquals(11, GrandDecorV9Block.computeLightLevel(GrandKind.OBSIDIAN_INCENSE_CENSER, 1));
        assertEquals(0, GrandDecorV9Block.computeLightLevel(GrandKind.OBSIDIAN_INCENSE_CENSER, 0));

        // Interactive hologram globe (Planet / Galaxy / Pantheon) & grate tints
        assertEquals(3, HologramProjection.values().length);
        assertEquals(HologramProjection.PLANET, HologramProjection.byMode(0));
        assertEquals(HologramProjection.GALAXY, HologramProjection.byMode(1));
        assertEquals(HologramProjection.PANTHEON, HologramProjection.byMode(2));
        assertEquals(3, GrateEnergyTint.values().length);

        for (GrandKind kind : GrandKind.values()) {
            int cur = kind.defaultMode();
            for (int step = 0; step < kind.modeCount(); step++) {
                int light = GrandDecorV9Block.computeLightLevel(kind, cur);
                int comp = GrandDecorV9Block.computeComparatorSignal(kind, cur);
                assertTrue(light >= 0 && light <= 15);
                assertTrue(comp >= 0 && comp <= 15);
                cur = GrandDecorV9Block.nextMode(kind, cur);
            }
            assertEquals(kind.defaultMode(), cur, kind + " mode cycle must wrap cleanly");
        }

        // All 6 VoxelShape box lists rotate cleanly across all 4 horizontal directions
        for (List<BoxBounds> boxes : List.of(
                ModGrandDecorV9.CHANDELIER_BOXES,
                ModGrandDecorV9.CARPET_RUNNER_BOXES,
                ModGrandDecorV9.TROPHY_SHELF_BOXES,
                ModGrandDecorV9.FLOOR_GRATE_BOXES,
                ModGrandDecorV9.HOLOGRAM_GLOBE_BOXES,
                ModGrandDecorV9.INCENSE_CENSER_BOXES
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
    void allModelsBlockstatesItemsLootRecipesVanillaTagsAndLabPbr13TexturesPassZeroZFightInvariants()
            throws IOException {
        Set<String> referencedModels = new HashSet<>();
        Set<String> referencedTextures = new HashSet<>();

        for (String id : ModGrandDecorV9.REGISTERED_BLOCK_IDS) {
            // 1. Blockstate (variants or multipart)
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            assertNoBom(bsPath);
            JsonObject bs = parseObject(bsPath);
            if (bs.has("variants")) {
                JsonObject variants = bs.getAsJsonObject("variants");
                assertTrue(variants.size() >= 4, "Blockstate needs >=4 variants: " + id);
                for (Map.Entry<String, JsonElement> e : variants.entrySet()) {
                    String ref = e.getValue().getAsJsonObject().get("model").getAsString();
                    assertTrue(ref.startsWith("latexcraft:block/"));
                    referencedModels.add(ref.substring("latexcraft:block/".length()));
                }
            } else if (bs.has("multipart")) {
                JsonArray mp = bs.getAsJsonArray("multipart");
                assertTrue(mp.size() >= 5, "Multipart blockstate needs >=5 parts: " + id);
                for (JsonElement part : mp) {
                    String ref = part.getAsJsonObject().getAsJsonObject("apply").get("model").getAsString();
                    assertTrue(ref.startsWith("latexcraft:block/"));
                    referencedModels.add(ref.substring("latexcraft:block/".length()));
                }
            } else {
                throw new AssertionError("Blockstate missing variants/multipart: " + id);
            }

            // 2. MC 26.4 items/<id>.json + calibrated 8-slot models/item/<id>.json
            Path itemDef = assetsRoot.resolve("items/" + id + ".json");
            assertTrue(Files.isRegularFile(itemDef), "Missing items/" + id + ".json");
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
            assertNotNull(display, "Item model missing display: " + id);
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), "Item model " + id + " missing display slot: " + slot);
            }

            // 3. MC 26.4 singular block loot table
            Path lootPath = dataLcRoot.resolve("loot_table/blocks/" + id + ".json");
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

            // 4. Survival shaped recipe
            Path recipePath = dataLcRoot.resolve("recipe/v67_" + id + ".json");
            assertTrue(Files.isRegularFile(recipePath), "Missing recipe: v67_" + id);
            assertNoBom(recipePath);
            JsonObject recipe = parseObject(recipePath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // 5. Vanilla fences & fence_gates tags
        Path fencesTag = dataMcRoot.resolve("tags/block/fences.json");
        Path gatesTag = dataMcRoot.resolve("tags/block/fence_gates.json");
        assertTrue(Files.isRegularFile(fencesTag), "Missing data/minecraft/tags/block/fences.json");
        assertTrue(Files.isRegularFile(gatesTag), "Missing data/minecraft/tags/block/fence_gates.json");
        assertNoBom(fencesTag);
        assertNoBom(gatesTag);
        JsonObject fObj = parseObject(fencesTag);
        assertFalse(fObj.get("replace").getAsBoolean());
        assertTrue(fObj.getAsJsonArray("values").toString().contains("latexcraft:gilded_obsidian_fence"));
        JsonObject gObj = parseObject(gatesTag);
        assertFalse(gObj.get("replace").getAsBoolean());
        assertTrue(gObj.getAsJsonArray("values").toString().contains("latexcraft:gilded_obsidian_fence_gate"));

        // 6. Verify all sculpted 3D block models (strictly [0..16] bounds, 0 AABB overlaps, translucent panes)
        assertTrue(referencedModels.size() >= 24, "Expected >=24 sculpted v67 block models, found " + referencedModels.size());
        for (String modelName : referencedModels) {
            Path mp = assetsRoot.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mp), "Missing block model: " + modelName);
            assertNoBom(mp);
            JsonObject mObj = parseObject(mp);
            if (modelName.contains("stained_glass_pane")) {
                assertEquals("translucent", mObj.get("render_type").getAsString(),
                        "Stained glass pane must set render_type=translucent: " + modelName);
            }
            JsonArray elements = mObj.getAsJsonArray("elements");
            assertNotNull(elements, "Block model missing elements: " + modelName);
            assertTrue(elements.size() >= 3 && elements.size() <= 32,
                    modelName + " element count out of [3..32]: " + elements.size());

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
                            modelName + " has Z-fighting 3D overlap between elements " + i + " and " + j);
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

        // 7. Verify all 12 Studio LabPBR 1.3 texture triplets (diffuse + _n + _s)
        assertEquals(12, referencedTextures.size(), "Expected all 12 v67_grand_* texture triplets used");
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : referencedTextures) {
            assertTrue(stem.startsWith("v67_grand_"), "Expected disjoint v67_grand_ prefix: " + stem);
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff);
            assertNotNull(norm);
            assertNotNull(spec);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dArgb = diff.getRGB(x, y);
                    int dA = (dArgb >>> 24) & 0xFF;
                    int dR = (dArgb >>> 16) & 0xFF;
                    int dG = (dArgb >>> 8) & 0xFF;
                    int dB = dArgb & 0xFF;
                    assertTrue(Math.max(dR, Math.max(dG, dB)) <= 232, stem + " exceeds Bliss maxRGB<=232");

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nB = nArgb & 0xFF;

                    if (dA < 255) {
                        assertEquals(255, sA, stem + " translucent/transparent pixel must have sA == 255");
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
    void langFragmentHasExactEnItParityNaturalItalianZeroBomAndZeroSharedConflicts() throws IOException {
        Path fragPath = testFragmentsRoot.resolve("_v67_decor_v9_lang.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing _v67_decor_v9_lang.json");
        assertNoBom(fragPath);

        JsonObject frag = parseObject(fragPath);
        JsonObject en = frag.getAsJsonObject("en_us");
        JsonObject it = frag.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch");
        assertEquals(27, en.size(), "Expected 27 EN + 27 IT keys");

        JsonObject sharedEn = parseObject(assetsRoot.resolve("lang/en_us.json"));
        JsonObject sharedIt = parseObject(assetsRoot.resolve("lang/it_it.json"));
        for (String key : en.keySet()) {
            assertFalse(sharedEn.has(key), "Key collides with shared en_us.json: " + key);
            assertFalse(sharedIt.has(key), "Key collides with shared it_it.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank());
            assertFalse(enVal.equals(itVal), "IT must be localized: " + key);
            assertNoBarePercent(enVal, key + " [en]");
            assertNoBarePercent(itVal, key + " [it]");
        }
        for (String id : ModGrandDecorV9.REGISTERED_BLOCK_IDS) {
            assertTrue(en.has("block.latexcraft." + id), "Missing EN block key: " + id);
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
