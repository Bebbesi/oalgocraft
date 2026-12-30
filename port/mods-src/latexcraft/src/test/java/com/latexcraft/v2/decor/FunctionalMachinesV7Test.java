package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.65's 4 Interactive Functional Dimension Machines
 * ({@link ModMachinesV7}).
 */
class FunctionalMachinesV7Test {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui", "ground", "fixed", "head",
            "firstperson_righthand", "firstperson_lefthand",
            "thirdperson_righthand", "thirdperson_lefthand"
    );
    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        projectRoot = cursor;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = projectRoot.resolve("src/main/resources/data/latexcraft");
        testResRoot = projectRoot.resolve("src/test/resources");
    }

    @Test
    void registrationContractWaterloggingLightAndMachineMathAreValid() throws Exception {
        assertEquals(
                List.of(
                        "latex_resonance_beacon",
                        "amethyst_crystal_anvil",
                        "obsidian_portal_waystone",
                        "velvet_alchemy_cauldron"
                ),
                ModMachinesV7.MACHINE_BLOCK_IDS
        );
        for (Class<?> cls : List.of(
                LatexResonanceBeaconBlock.class,
                AmethystCrystalAnvilBlock.class,
                ObsidianPortalWaystoneBlock.class,
                VelvetAlchemyCauldronBlock.class
        )) {
            assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement SimpleWaterloggedBlock");
        }
        assertEquals(15, FunctionalMachineV7Math.BEACON_ACTIVE_LIGHT);
        assertEquals(12, FunctionalMachineV7Math.WAYSTONE_LIGHT);
        assertEquals(10, FunctionalMachineV7Math.CAULDRON_LIGHT);

        Method regMethod = ModMachinesV7.class.getMethod(
                "register", DeferredRegister.Blocks.class, DeferredRegister.Items.class);
        assertNotNull(regMethod);

        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModMachinesV7.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModMachinesV7.MOD_ID);
        ModMachinesV7.RegisteredMachinesV7 reg = ModMachinesV7.register(blocks, items);
        assertNotNull(reg);
        assertEquals(ModMachinesV7.MACHINE_BLOCK_IDS,
                reg.blocksAsList().stream().map(DeferredBlock::getId).map(id -> id.getPath()).toList());
        assertEquals(ModMachinesV7.MACHINE_BLOCK_IDS,
                reg.itemsAsList().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());

        // 1. Beacon Sanctuary Aura radius & refresh math
        assertTrue(FunctionalMachineV7Math.isWithinBeaconAura(16.0, 4.0, 16.0));
        assertFalse(FunctionalMachineV7Math.isWithinBeaconAura(25.0, 0.0, 0.0));
        assertFalse(FunctionalMachineV7Math.isWithinBeaconAura(Double.NaN, 0.0, 0.0));
        assertTrue(FunctionalMachineV7Math.shouldRefreshAuraEffect(-1, -1, 0, 50));
        assertFalse(FunctionalMachineV7Math.shouldRefreshAuraEffect(80, 0, 0, 50));
        assertFalse(FunctionalMachineV7Math.shouldRefreshAuraEffect(10, 1, 0, 50),
                "Beacon aura must never overwrite a stronger active buff amplifier");

        // 2. Amethyst Crystal Anvil 35% zero-XP repair math
        assertEquals(250, FunctionalMachineV7Math.computeRepairedDamageValue(600, 1000));
        assertEquals(350, FunctionalMachineV7Math.computeRestoredDurabilityPoints(600, 1000));
        assertEquals(0, FunctionalMachineV7Math.computeRepairedDamageValue(120, 1000));
        assertEquals(0, FunctionalMachineV7Math.computeRepairedDamageValue(0, 1000));
        assertTrue(FunctionalMachineV7Math.isRepairableLatexCraftItem("latexcraft", true, 50));
        assertFalse(FunctionalMachineV7Math.isRepairableLatexCraftItem("minecraft", true, 50));
        assertFalse(FunctionalMachineV7Math.isRepairableLatexCraftItem("latexcraft", true, 0));
        assertTrue(FunctionalMachineV7Math.isCrystalAnvilReagent("latexcraft", "rubber_steel_ingot"));
        assertTrue(FunctionalMachineV7Math.isCrystalAnvilReagent("latexcraft", "obsidian_latex_crystal"));
        assertFalse(FunctionalMachineV7Math.isCrystalAnvilReagent("minecraft", "iron_ingot"));

        // 3. Velvet Alchemy Cauldron 5-formula cycle
        assertEquals(5, FunctionalMachineV7Math.CAULDRON_FORMULA_COUNT);
        assertEquals("luminous_lotus_tea", FunctionalMachineV7Math.brewFormulaItemId(0));
        assertEquals(1, FunctionalMachineV7Math.nextBrewFormulaIndex(0));
        assertEquals(0, FunctionalMachineV7Math.nextBrewFormulaIndex(4));
    }

    @Test
    void all4MachinesHaveSculptedZeroZFight3DModelsStudioLabPbrMc264AssetsAndSingularLoot() throws IOException {
        // 1. Studio LabPBR 1.3 checks on all 4 opaque 64x64 machine texture triplets
        for (String stem : List.of(
                "v65_machine_beacon", "v65_machine_anvil", "v65_machine_waystone", "v65_machine_cauldron")) {
            BufferedImage diff = ImageIO.read(assetsRoot.resolve("textures/block/" + stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(assetsRoot.resolve("textures/block/" + stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(assetsRoot.resolve("textures/block/" + stem + "_s.png").toFile());
            assertNotNull(diff);
            assertNotNull(norm);
            assertNotNull(spec);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());

            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            int n = 64 * 64, minAo = 255, minPom = 255, maxMetalR = 0, transEmissive = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int np = norm.getRGB(x, y);
                    int nr = (np >>> 16) & 0xFF, ng = (np >>> 8) & 0xFF, nb = np & 0xFF, na = (np >>> 24) & 0xFF;
                    sumR += nr; sumG += ng; sumR2 += nr * nr; sumG2 += ng * ng;
                    minAo = Math.min(minAo, nb);
                    minPom = Math.min(minPom, na);
                    int sp = spec.getRGB(x, y);
                    int sr = (sp >>> 16) & 0xFF, sg = (sp >>> 8) & 0xFF, sa = (sp >>> 24) & 0xFF;
                    if (sg >= 230) {
                        maxMetalR = Math.max(maxMetalR, sr);
                    }
                    if (da == 0 && sa < 255) {
                        transEmissive++;
                    }
                }
            }
            double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
            double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
            assertTrue(stdR <= 10.0 && stdG <= 10.0, stem + " _n std > 10.0");
            assertTrue(minAo >= 200 && minPom >= 195, stem + " AO/POM below Studio floor");
            assertTrue(maxMetalR <= 185, stem + " metallic smoothness too high: " + maxMetalR);
            assertEquals(0, transEmissive, stem + " transparent-pixel emissive leak!");
        }

        // 2. Sculpted 3D models (including beacon standby) — 0 Z-fighting, valid rotations, 8 display slots
        for (String modelName : List.of(
                "latex_resonance_beacon", "latex_resonance_beacon_standby",
                "amethyst_crystal_anvil", "obsidian_portal_waystone", "velvet_alchemy_cauldron")) {
            JsonObject model = parseJsonNoBom(assetsRoot.resolve("models/block/" + modelName + ".json"));
            JsonObject display = model.getAsJsonObject("display");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), "Missing display slot " + slot + " in " + modelName);
            }
            JsonArray elems = model.getAsJsonArray("elements");
            assertTrue(elems.size() >= 15, "Expected rich sculpted 3D model (>=15 elems) for " + modelName);

            List<double[]> uf = new ArrayList<>(), ut = new ArrayList<>();
            for (int i = 0; i < elems.size(); i++) {
                JsonObject el = elems.get(i).getAsJsonObject();
                double[] f = vec3(el.getAsJsonArray("from")), t = vec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(t[a] > f[a], "Degenerate element in " + modelName);
                }
                if (el.has("rotation")) {
                    assertTrue(VALID_MC_ROTATIONS.contains(el.getAsJsonObject("rotation").get("angle").getAsDouble()));
                } else {
                    uf.add(f); ut.add(t);
                }
            }
            for (int i = 0; i < uf.size(); i++) {
                for (int j = i + 1; j < uf.size(); j++) {
                    double ox = Math.min(ut.get(i)[0], ut.get(j)[0]) - Math.max(uf.get(i)[0], uf.get(j)[0]);
                    double oy = Math.min(ut.get(i)[1], ut.get(j)[1]) - Math.max(uf.get(i)[1], uf.get(j)[1]);
                    double oz = Math.min(ut.get(i)[2], ut.get(j)[2]) - Math.max(uf.get(i)[2], uf.get(j)[2]);
                    assertFalse(ox > 0.015 && oy > 0.015 && oz > 0.015,
                            "Z-fighting overlap in " + modelName + " between elems " + i + " & " + j);
                }
            }
        }

        // 3. Blockstates, MC 26.4 items, item models & singular block loot tables
        for (String id : ModMachinesV7.MACHINE_BLOCK_IDS) {
            parseJsonNoBom(assetsRoot.resolve("blockstates/" + id + ".json"));
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertEquals("latexcraft:block/" + id, itemModel.get("parent").getAsString());

            JsonObject loot = parseJsonNoBom(dataRoot.resolve("loot_table/blocks/" + id + ".json"));
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition") && !pool.has("conditions"));
            assertEquals("minecraft:survives_explosion", pool.getAsJsonObject("condition").get("type").getAsString());
        }
    }

    @Test
    void all4SurvivalRecipesReferenceValidIngredientsWithZeroCollisions() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        Set<String> ourNames = new HashSet<>();
        for (String id : ModMachinesV7.MACHINE_BLOCK_IDS) {
            ourNames.add("v65_" + id + ".json");
        }

        Map<String, List<String>> existingSigs = new HashMap<>();
        try (Stream<Path> walk = Files.list(recipeDir)) {
            for (Path rf : walk.filter(p -> p.toString().endsWith(".json")).toList()) {
                String fn = rf.getFileName().toString();
                if (ourNames.contains(fn)) {
                    continue;
                }
                JsonObject obj = parseJsonNoBom(rf);
                if ("minecraft:crafting_shaped".equals(obj.get("type").getAsString())) {
                    for (String sig : shapedSigsWithMirror(obj)) {
                        existingSigs.computeIfAbsent(sig, k -> new ArrayList<>()).add(fn);
                    }
                }
            }
        }

        Set<String> seenOurs = new HashSet<>();
        for (String id : ModMachinesV7.MACHINE_BLOCK_IDS) {
            String fn = "v65_" + id + ".json";
            JsonObject recipe = parseJsonNoBom(recipeDir.resolve(fn));
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + id, recipe.getAsJsonObject("result").get("id").getAsString());
            for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
                String ing = e.getValue().getAsString();
                if (ing.startsWith("latexcraft:")) {
                    String stem = ing.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Missing ingredient item def: " + ing + " in " + fn);
                }
            }
            for (String sig : shapedSigsWithMirror(recipe)) {
                assertFalse(existingSigs.containsKey(sig),
                        "Recipe collision for " + fn + " with " + existingSigs.get(sig));
            }
            assertTrue(seenOurs.add(shapedSigsWithMirror(recipe).get(0)));
        }
    }

    @Test
    void langFragmentHas100PercentEnItParityZeroBomAndProperPercentEscaping() throws IOException {
        JsonObject root = parseJsonNoBom(testResRoot.resolve("_fragments/_v65_machines_v7_lang.json"));
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang parity mismatch");
        assertEquals(14, en.size());
        for (String id : ModMachinesV7.MACHINE_BLOCK_IDS) {
            assertTrue(en.has("block.latexcraft." + id));
        }
        for (String k : en.keySet()) {
            String ev = en.get(k).getAsString();
            String iv = it.get(k).getAsString();
            assertFalse(ev.isBlank() || iv.isBlank(), "Blank lang value for " + k);
            assertFalse(BARE_PERCENT.matcher(ev).find(), "Unescaped bare '%' in EN " + k);
            assertFalse(BARE_PERCENT.matcher(iv).find(), "Unescaped bare '%' in IT " + k);
        }
    }

    @Test
    void serverSafetyAndZeroStaticMemoryLeaksInAllMachineClasses() {
        for (Class<?> cls : List.of(
                ModMachinesV7.class,
                FunctionalMachineV7Math.class,
                LatexResonanceBeaconBlock.class,
                AmethystCrystalAnvilBlock.class,
                ObsidianPortalWaystoneBlock.class,
                VelvetAlchemyCauldronBlock.class
        )) {
            for (Field f : cls.getDeclaredFields()) {
                if (!Modifier.isStatic(f.getModifiers())) {
                    continue;
                }
                String tn = f.getType().getName();
                assertFalse(tn.contains("HashMap") || tn.contains("ArrayList") || tn.contains("WeakHashMap"),
                        "Mutable static collection in " + cls.getSimpleName() + "." + f.getName());
            }
        }
    }

    private static List<String> shapedSigsWithMirror(JsonObject recipe) {
        Map<Character, String> km = new HashMap<>();
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            km.put(e.getKey().charAt(0), e.getValue().toString());
        }
        List<List<String>> rows = new ArrayList<>();
        for (JsonElement rowEl : recipe.getAsJsonArray("pattern")) {
            String row = rowEl.getAsString();
            List<String> cells = new ArrayList<>(row.length());
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                cells.add(c == ' ' ? "_" : km.getOrDefault(c, "?"));
            }
            rows.add(cells);
        }
        String fwd = serialize(rows);
        List<List<String>> mir = new ArrayList<>();
        for (List<String> r : rows) {
            List<String> rev = new ArrayList<>(r);
            Collections.reverse(rev);
            mir.add(rev);
        }
        return List.of(fwd, serialize(mir));
    }

    private static String serialize(List<List<String>> grid) {
        StringBuilder sb = new StringBuilder();
        for (List<String> row : grid) {
            for (String cell : row) {
                sb.append(cell).append('|');
            }
            sb.append('/');
        }
        return sb.toString();
    }

    private static double[] vec3(JsonArray a) {
        return new double[]{a.get(0).getAsDouble(), a.get(1).getAsDouble(), a.get(2).getAsDouble()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
