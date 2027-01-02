package com.latexcraft.v3.blocks.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.nature.LatexFluidLoggable;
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
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.fml.loading.FMLLoader;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for all 42 LatexCraft v3 high-detail 3D Decorative, Fanatic
 * Temple, Containment Lab &amp; Dungeon/Aquatic Props ({@link ModDecorV3}).
 */
class DecorV3Test {

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );

    private static final Pattern PLACEHOLDER_RE = Pattern.compile("%(?:(\\d+)\\$)?[-#+ 0,(]*\\d*(?:\\.\\d+)?([a-zA-Z%])");

    private static Path modRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path fragmentPath;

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
        fragmentPath = modRoot.resolve("tools/v3_fragments/lc1_decor_36var.json");
    }

    @Test
    void allFortyTwoDecorPropsRegisterCleanlyWithExactCategoryCountsLightAndRedstoneLogic() throws Exception {
        List<String> ids = ModDecorV3.ALL_BLOCK_IDS;
        assertEquals(42, ids.size(), "Expected exactly 42 v3 decorative props (>=36 required)");
        assertEquals(42, new HashSet<>(ids).size(), "Duplicate v3_decor block IDs");
        assertEquals(15, ModDecorV3.TEMPLE_BLOCK_IDS.size(), "Expected 15 Fanatic Temple & Ritual props");
        assertEquals(15, ModDecorV3.LAB_BLOCK_IDS.size(), "Expected 15 Containment Lab & Industrial props");
        assertEquals(12, ModDecorV3.DUNGEON_AQUATIC_BLOCK_IDS.size(), "Expected 12 Dungeon, Cavern & Aquatic props");
        assertEquals(4, ModDecorV3.AQUATIC_FLUIDLOGGED_IDS.size(), "Expected 4 multi-fluid-loggable aquatic props");

        for (String id : ids) {
            assertTrue(id.startsWith("v3_decor_"), "All v3 decor IDs must use v3_decor_ prefix: " + id);
            assertTrue(id.matches("^[a-z0-9_]+$"), "Invalid resource path: " + id);
            assertTrue(ModDecorV3.PEAK_LIGHT_LEVELS.containsKey(id), "Missing PEAK_LIGHT_LEVELS entry: " + id);
        }

        // Verify standalone DeferredRegister registration & Block-class static helpers when FML Loader is active
        if (FMLLoader.getCurrentOrNull() != null) {
            DeferredRegister.Blocks testBlocks = DeferredRegister.createBlocks(ModDecorV3.MOD_ID);
            DeferredRegister.Items testItems = DeferredRegister.createItems(ModDecorV3.MOD_ID);
            ModDecorV3.RegisteredDecorV3 reg = ModDecorV3.registerInto(testBlocks, testItems);
            assertEquals(42, reg.blocks().size());
            assertEquals(42, reg.items().size());
            assertEquals(42, ModDecorV3.allBlocks().size());
            assertEquals(42, ModDecorV3.allItems().size());

            assertEquals(7, PressurizedPipeV3Block.computeLightLevel(true));
            assertEquals(3, PressurizedPipeV3Block.computeLightLevel(false));
            assertEquals(15, PressurizedPipeV3Block.computeComparatorSignal(true));
            assertEquals(4, PressurizedPipeV3Block.computeComparatorSignal(false));

            assertEquals(11, EmergencyShutoffLeverV3Block.computeLightLevel(true));
            assertEquals(4, EmergencyShutoffLeverV3Block.computeLightLevel(false));
            assertEquals(15, EmergencyShutoffLeverV3Block.computeRedstoneSignal(true));
            assertEquals(0, EmergencyShutoffLeverV3Block.computeRedstoneSignal(false));
        }

        // Verify fluid-logging, door, pipe & redstone class contracts (bootstrap-free reflection)
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(DecorPropV3Block.class));
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(AquaticDecorPropV3Block.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(PressurizedPipeV3Block.class));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(EmergencyShutoffLeverV3Block.class));
        assertTrue(DoorBlock.class.isAssignableFrom(BulkheadDoorV3Block.class));

        for (Class<?> cls : List.of(
                DecorPropV3Block.class,
                PressurizedPipeV3Block.class,
                EmergencyShutoffLeverV3Block.class,
                BulkheadDoorV3Block.class
        )) {
            assertEquals(VoxelShape.class, cls.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
            assertEquals(boolean.class, cls.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());
        }

        // Bootstrap-free deterministic pipe & lever archetype checks
        assertEquals(7, DecorV3Archetype.PRESSURIZED_PIPE.computeLightLevel(1));
        assertEquals(3, DecorV3Archetype.PRESSURIZED_PIPE.computeLightLevel(0));
        assertEquals(11, DecorV3Archetype.EMERGENCY_SHUTOFF_LEVER.computeLightLevel(1));
        assertEquals(4, DecorV3Archetype.EMERGENCY_SHUTOFF_LEVER.computeLightLevel(0));

        for (DecorV3Archetype arch : DecorV3Archetype.values()) {
            int cur = arch.defaultMode();
            for (int step = 0; step < arch.modeCount(); step++) {
                int light = arch.computeLightLevel(cur);
                int comp = arch.computeComparatorSignal(cur);
                assertTrue(light >= 0 && light <= 15, arch + " light out of bounds: " + light);
                assertTrue(comp >= 0 && comp <= 15, arch + " comparator out of bounds: " + comp);
                cur = arch.nextMode(cur);
            }
            assertEquals(arch.defaultMode(), cur, arch + " mode cycle must wrap cleanly");

            assertFalse(arch.northBoxes().isEmpty(), arch + " missing VoxelShape boxes");
            for (Direction dir : List.of(Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST)) {
                for (DecorBoxBounds box : arch.northBoxes()) {
                    assertNotNull(box.rotateFromNorth(dir));
                }
            }
        }
    }

    @Test
    void javaPackageIsDedicatedServerSafeZeroBomZeroStaticMapLeaksAndZeroGcAnimateTick() throws IOException {
        Path pkgDir = modRoot.resolve("src/main/java/com/latexcraft/v3/blocks/decor");
        assertTrue(Files.isDirectory(pkgDir), "Missing package directory: " + pkgDir);

        List<Path> javaFiles;
        try (Stream<Path> s = Files.list(pkgDir)) {
            javaFiles = s.filter(p -> p.toString().endsWith(".java")).sorted().toList();
        }
        assertTrue(javaFiles.size() >= 8, "Expected >=8 Java classes in com.latexcraft.v3.blocks.decor");

        for (Path p : javaFiles) {
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), p.getFileName() + " must NEVER reference client packages");
            assertFalse(src.contains("com.mojang.blaze3d."), p.getFileName() + " must NEVER reference blaze3d");
            assertFalse(src.contains("HashMap<") || src.contains("ConcurrentHashMap<"),
                    p.getFileName() + " must not hold static mutable entity/level maps");

            int animIdx = src.indexOf("public void animateTick");
            if (animIdx >= 0) {
                assertFalse(src.substring(animIdx).contains("new DustParticleOptions"),
                        p.getFileName() + " animateTick must NEVER allocate DustParticleOptions per tick");
            }
        }
    }

    @Test
    void allModelsBlockstatesItemsLootRecipesAndLabPbr13TexturesPassZeroZFightAndBlissInvariants()
            throws IOException {
        Set<String> referencedModels = new HashSet<>();
        Set<String> referencedTextures = new HashSet<>();

        for (String id : ModDecorV3.ALL_BLOCK_IDS) {
            // 1. Blockstate (variants or multipart)
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            assertNoBom(bsPath);
            JsonObject bs = parseObject(bsPath);
            if (bs.has("variants")) {
                JsonObject variants = bs.getAsJsonObject("variants");
                assertTrue(variants.size() >= 8, "Blockstate needs >=8 variants: " + id);
                for (Map.Entry<String, JsonElement> e : variants.entrySet()) {
                    String ref = e.getValue().getAsJsonObject().get("model").getAsString();
                    assertTrue(ref.startsWith("latexcraft:block/"), "Unexpected model ref: " + ref);
                    referencedModels.add(ref.substring("latexcraft:block/".length()));
                }
            } else if (bs.has("multipart")) {
                JsonArray mp = bs.getAsJsonArray("multipart");
                assertTrue(mp.size() >= 14, "Pipe multipart needs >=14 parts: " + id);
                for (JsonElement part : mp) {
                    String ref = part.getAsJsonObject().getAsJsonObject("apply").get("model").getAsString();
                    assertTrue(ref.startsWith("latexcraft:block/"), "Unexpected multipart ref: " + ref);
                    referencedModels.add(ref.substring("latexcraft:block/".length()));
                }
            } else {
                throw new AssertionError("Blockstate missing variants/multipart: " + id);
            }

            // 2. MC 26.4 client item def + 8-slot models/item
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
            JsonObject loot = parseObject(lootPath);
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            JsonObject pool0 = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool0.has("condition"), "Loot pool missing singular 'condition': " + id);
            assertEquals("latexcraft:" + id,
                    pool0.getAsJsonArray("entries").get(0).getAsJsonObject().get("name").getAsString());

            // 4. Survival shaped recipe
            Path recipePath = dataLcRoot.resolve("recipe/" + id + ".json");
            assertTrue(Files.isRegularFile(recipePath), "Missing recipe: " + id);
            assertNoBom(recipePath);
            JsonObject recipe = parseObject(recipePath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
        }

        // 5. Verify all sculpted 3D block models (strictly [0..16], 0 AABB Z-fighting overlaps)
        assertTrue(referencedModels.size() >= 100,
                "Expected >=100 sculpted 3D block models across 42 props & states, found " + referencedModels.size());
        int totalElements = 0;
        for (String modelName : referencedModels) {
            Path mp = assetsRoot.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mp), "Missing block model: " + modelName);
            assertNoBom(mp);
            JsonObject mObj = parseObject(mp);
            if (modelName.contains("rose_window")
                    || modelName.contains("specimen_tube")
                    || modelName.contains("jelly_lantern")
                    || modelName.contains("bulkhead_door_top")) {
                assertEquals("translucent", mObj.get("render_type").getAsString(),
                        "Translucent prop model must declare render_type=translucent: " + modelName);
            }
            JsonArray elements = mObj.getAsJsonArray("elements");
            assertNotNull(elements, "Block model missing elements: " + modelName);
            assertTrue(elements.size() >= 4 && elements.size() <= 32,
                    modelName + " element count out of [4..32]: " + elements.size());
            totalElements += elements.size();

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
        assertTrue(totalElements >= 1200, "Expected rich 3D geometry (>=1200 total elements), found " + totalElements);

        // 6. Verify all 24 Studio LabPBR 1.3 texture triplets (diffuse + _n + _s)
        assertEquals(24, referencedTextures.size(), "Expected all 24 v3_decor_mat_* texture triplets used");
        Path texDir = assetsRoot.resolve("textures/block");
        for (String stem : referencedTextures) {
            assertTrue(stem.startsWith("v3_decor_mat_"), "Expected disjoint v3_decor_mat_ prefix: " + stem);
            BufferedImage diff = ImageIO.read(texDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse PNG: " + stem);
            assertNotNull(norm, "Missing normal _n PNG: " + stem);
            assertNotNull(spec, "Missing specular _s PNG: " + stem);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            double sumNR = 0, sumNG = 0, sumNR2 = 0, sumNG2 = 0;
            double sumSR = 0, sumSG = 0, sumSR2 = 0, sumSG2 = 0;
            int pxCount = 64 * 64;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int dArgb = diff.getRGB(x, y);
                    int dA = (dArgb >>> 24) & 0xFF;
                    int dR = (dArgb >>> 16) & 0xFF;
                    int dG = (dArgb >>> 8) & 0xFF;
                    int dB = dArgb & 0xFF;
                    assertTrue(Math.max(dR, Math.max(dG, dB)) <= 232, stem + " exceeds Bliss maxRGB<=232");
                    if (dA == 0) {
                        assertEquals(0, dR | dG | dB, stem + " has transparent RGB leak");
                    }

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;

                    assertTrue(nR >= 90 && nR <= 166, stem + "_n R out of [90..166]: " + nR);
                    assertTrue(nG >= 90 && nG <= 166, stem + "_n G out of [90..166]: " + nG);
                    assertTrue(nA >= 192 && nB >= 218, stem + "_n AO/POM out of LabPBR 1.3 Studio range");

                    if (dA < 255) {
                        assertEquals(255, sA, stem + " translucent pixel must have sA == 255");
                    }
                    assertTrue(sA >= 1, stem + "_s alpha=0 invalid in LabPBR 1.3");
                    assertTrue(sG != 255, stem + "_s G==255 invalid in LabPBR 1.3");
                    if (sG >= 230) {
                        assertTrue(sR <= 210 && sG <= 254, stem + "_s metal out of Studio bounds");
                    } else {
                        assertTrue(sR <= 245, stem + "_s dielectric R>245: " + sR);
                    }

                    sumNR += nR; sumNR2 += (double) nR * nR;
                    sumNG += nG; sumNG2 += (double) nG * nG;
                    sumSR += sR; sumSR2 += (double) sR * sR;
                    sumSG += sG; sumSG2 += (double) sG * sG;
                }
            }
            double meanNR = sumNR / pxCount;
            double meanNG = sumNG / pxCount;
            double stdNR = Math.sqrt(Math.max(0.0, sumNR2 / pxCount - meanNR * meanNR));
            double stdNG = Math.sqrt(Math.max(0.0, sumNG2 / pxCount - meanNG * meanNG));
            double meanSR = sumSR / pxCount;
            double meanSG = sumSG / pxCount;
            double stdSR = Math.sqrt(Math.max(0.0, sumSR2 / pxCount - meanSR * meanSR));
            double stdSG = Math.sqrt(Math.max(0.0, sumSG2 / pxCount - meanSG * meanSG));
            assertTrue(Math.abs(meanNR - 128.0) <= 4.0 && Math.abs(meanNG - 128.0) <= 4.0,
                    stem + "_n mean off-center: " + meanNR + ", " + meanNG);
            assertTrue(stdNR <= 16.0 && stdNG <= 16.0 && (stdNR >= 0.8 || stdNG >= 0.8),
                    stem + "_n std out of [0.8..16.0]: " + stdNR + ", " + stdNG);
            assertTrue(stdSR >= 0.5 || stdSG >= 0.5,
                    stem + "_s is flat (stdR=" + stdSR + ", stdG=" + stdSG + ")");
        }
    }

    @Test
    void v3FragmentHasCompleteBootstrapCreativeTagsAndExactEnItLangParity() throws IOException {
        assertTrue(Files.isRegularFile(fragmentPath), "Missing fragment: " + fragmentPath);
        assertNoBom(fragmentPath);
        JsonObject frag = parseObject(fragmentPath);
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc1-decor-36var", frag.get("worker").getAsString());

        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        assertEquals("com.latexcraft.v3.blocks.decor.ModDecorV3",
                boot.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray decorItems = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("decor");
        assertEquals(42, decorItems.size());
        Set<String> creativeSet = new HashSet<>();
        for (JsonElement e : decorItems) {
            creativeSet.add(e.getAsString());
        }
        assertEquals(new HashSet<>(ModDecorV3.ALL_BLOCK_IDS), creativeSet);

        // EN / IT lang parity & placeholder match
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "Fragment EN/IT lang key parity mismatch");
        for (String id : ModDecorV3.ALL_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(langEn.has(key), "Missing lang_en key: " + key);
            assertTrue(langIt.has(key), "Missing lang_it key: " + key);
            assertFalse(langEn.get(key).getAsString().equals(langIt.get(key).getAsString()),
                    "IT translation must be localized: " + key);
        }
        for (String key : langEn.keySet()) {
            String enVal = langEn.get(key).getAsString();
            String itVal = langIt.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank translation for " + key);
            assertFalse(enVal.equals(itVal), "Untranslated EN==IT lang entry: " + key + " = " + enVal);
            assertEquals(extractPlaceholders(enVal), extractPlaceholders(itVal),
                    "Format placeholder mismatch for " + key);
        }

        // Singular MC 26.4 tag keys only + 1:1 door block/item tag parity
        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains(":blocks/") || tagKey.contains(":items/"),
                    "Legacy plural tag key forbidden in MC 26.4: " + tagKey);
        }
        assertTrue(tags.has("minecraft:block/mineable/pickaxe"));
        assertTrue(tags.has("minecraft:block/doors"));
        assertTrue(tags.has("minecraft:item/doors"));
        assertEquals(tags.getAsJsonArray("minecraft:block/doors"), tags.getAsJsonArray("minecraft:item/doors"),
                "1:1 block/item parity required for minecraft:*/doors");
        assertEquals(42, tags.getAsJsonArray("latexcraft:block/v3_decor").size());
        assertEquals(15, tags.getAsJsonArray("latexcraft:block/v3_decor_temple").size());
        assertEquals(15, tags.getAsJsonArray("latexcraft:block/v3_decor_lab").size());
        assertEquals(12, tags.getAsJsonArray("latexcraft:block/v3_decor_dungeon_aquatic").size());
        assertEquals(4, tags.getAsJsonArray("latexcraft:block/v3_decor_aquatic_fluidlogged").size());
    }

    private static List<String> extractPlaceholders(String value) {
        List<String> list = new ArrayList<>();
        Matcher m = PLACEHOLDER_RE.matcher(value);
        while (m.find()) {
            if (!"%".equals(m.group(2))) {
                list.add((m.group(1) != null ? m.group(1) + "$" : "") + m.group(2));
            }
        }
        return list;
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
