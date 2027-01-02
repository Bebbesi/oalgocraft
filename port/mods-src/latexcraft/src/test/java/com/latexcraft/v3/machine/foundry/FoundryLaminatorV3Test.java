package com.latexcraft.v3.machine.foundry;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive Wave-1 v3 JUnit 5 verification suite for the <strong>Molten Latex Foundry</strong>
 * ({@code latexcraft:molten_latex_foundry}) and <strong>Steel-Rubber Laminator</strong>
 * ({@code latexcraft:steel_rubber_laminator}).
 *
 * <p>Covers:
 * <ul>
 *   <li>Canonical registry IDs, uniqueness, and path invariants</li>
 *   <li>Molten alloying recipe resolution (order-independent dual slots, Wave-1 minerals, fluid thresholds)</li>
 *   <li>Molten Black Latex Lava fuel reservation &amp; crucible thermal superheat dynamics</li>
 *   <li>Steel-Rubber Laminator recipe resolution (dry &amp; wet bonding, Wave-1 minerals, hydraulic pressure curve)</li>
 *   <li>16-bit {@code ContainerData} &amp; MC 26.4 {@code ValueInput}/{@code ValueOutput} NBT sanitization</li>
 *   <li>Dedicated-server side-safety (zero client/JEI imports in common classes)</li>
 *   <li>JSON recipes (25+ molten_alloying, 24+ laminating, 2 machine crafts, zero duplicates), 3D block models,
 *       MC 26.4 loot tables, LabPBR 1.3 textures, GUIs, and V3 fragment parity</li>
 * </ul>
 */
class FoundryLaminatorV3Test {

    private static Path projectRoot;
    private static Path mainJavaDir;
    private static Path resourcesDir;
    private static Path assetsDir;
    private static Path dataDir;

    @BeforeAll
    static void locateProjectRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cur;
                mainJavaDir = cur.resolve("src/main/java/com/latexcraft/v3/machine/foundry");
                resourcesDir = cur.resolve("src/main/resources");
                assetsDir = resourcesDir.resolve("assets/latexcraft");
                dataDir = resourcesDir.resolve("data/latexcraft");
                break;
            }
            cur = cur.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root");
    }

    @Test
    void registryIdsAreValidUniqueAndMatchExpectedPrefixes() {
        assertEquals(2, FoundryLaminatorIds.MACHINE_BLOCK_IDS.size());
        assertEquals(6, FoundryLaminatorIds.FOUNDRY_ITEM_IDS.size());
        assertEquals(6, FoundryLaminatorIds.LAMINATOR_ITEM_IDS.size());
        assertEquals(14, FoundryLaminatorIds.ALL_CREATIVE_ITEM_IDS.size());
        assertEquals(14, new HashSet<>(FoundryLaminatorIds.ALL_CREATIVE_ITEM_IDS).size());

        for (String id : FoundryLaminatorIds.ALL_CREATIVE_ITEM_IDS) {
            assertTrue(FoundryLaminatorIds.isValidPath(id), "Invalid registry path: " + id);
        }
        for (String id : FoundryLaminatorIds.FOUNDRY_ITEM_IDS) {
            assertTrue(id.startsWith("molten_foundry_"), "Foundry item must use molten_foundry_ prefix: " + id);
        }
        for (String id : FoundryLaminatorIds.LAMINATOR_ITEM_IDS) {
            assertTrue(id.startsWith("steel_laminator_"), "Laminator item must use steel_laminator_ prefix: " + id);
        }

        // Canonical molten black latex lava fluid IDs locked with lc1-molten-fluid
        assertTrue(FoundryLaminatorIds.isAcceptedMoltenLatexFluidId("latexcraft:molten_latex"));
        assertTrue(FoundryLaminatorIds.isAcceptedMoltenLatexFluidId("latexcraft:molten_latex_flowing"));
        assertFalse(FoundryLaminatorIds.isAcceptedMoltenLatexFluidId("minecraft:lava"));
        assertFalse(FoundryLaminatorIds.isAcceptedMoltenLatexFluidId("latexcraft:liquid_latex"));
        assertFalse(FoundryLaminatorIds.isAcceptedMoltenLatexFluidId(null));
    }

    @Test
    void moltenFoundryResolvesMineralAndStandaloneAlloyingRecipesOrderIndependently() {
        List<MoltenFoundryLogic.AlloyRecipeSpec> builtins = MoltenFoundryLogic.getBuiltinRecipes();
        assertTrue(builtins.size() >= 24, "Expected >= 24 built-in alloying recipes, found " + builtins.size());

        // 1. Obsidian-Quartz + Vulcanized Rubber + 250 mB molten_latex -> Obsidian-Rubber Ingot x2 (both slot orders!)
        Optional<MoltenFoundryLogic.AlloyRecipeSpec> fwd = MoltenFoundryLogic.resolveBuiltinRecipe(
                "latexcraft:obsidian_quartz_shard", "latexcraft:vulcanized_rubber", 250);
        Optional<MoltenFoundryLogic.AlloyRecipeSpec> rev = MoltenFoundryLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanized_rubber", "latexcraft:obsidian_quartz_shard", 250);
        assertTrue(fwd.isPresent());
        assertTrue(rev.isPresent());
        assertEquals(fwd.get().id(), rev.get().id());
        assertFalse(fwd.get().isSwappedMatch("latexcraft:obsidian_quartz_shard", "latexcraft:vulcanized_rubber"));
        assertTrue(rev.get().isSwappedMatch("latexcraft:vulcanized_rubber", "latexcraft:obsidian_quartz_shard"));
        assertEquals("latexcraft:molten_foundry_obsidian_rubber_ingot", fwd.get().outputId());

        // Insufficient molten_latex (< 250 mB) must fail to match
        assertTrue(MoltenFoundryLogic.resolveBuiltinRecipe(
                "latexcraft:obsidian_quartz_shard", "latexcraft:vulcanized_rubber", 249).isEmpty());

        // 2. Ferro-Polymer + Raw Vulcanite -> Molten-Latex Steel Ingot x3
        Optional<MoltenFoundryLogic.AlloyRecipeSpec> ferro = MoltenFoundryLogic.resolveBuiltinRecipe(
                "latexcraft:ferro_polymer_ingot", "latexcraft:raw_vulcanite", 250);
        assertTrue(ferro.isPresent());
        assertEquals("latexcraft:molten_foundry_steel_ingot", ferro.get().outputId());
        assertEquals(3, ferro.get().outputCount());

        // 3. Chrome-Ferrite + Ferro-Polymer + 500 mB -> Reinforced Structural Beam x3
        Optional<MoltenFoundryLogic.AlloyRecipeSpec> beam = MoltenFoundryLogic.resolveBuiltinRecipe(
                "latexcraft:chrome_ferrite_ingot", "latexcraft:ferro_polymer_ingot", 500);
        assertTrue(beam.isPresent());
        assertEquals("latexcraft:molten_foundry_structural_beam", beam.get().outputId());
        assertEquals(3, beam.get().outputCount());
    }

    @Test
    void moltenFoundryFluidFuelReservationAndThermalSuperheatCurveWorkCorrectly() {
        // Must NEVER burn molten latex as fuel if doing so starves the active alloying recipe's fluid cost
        assertFalse(MoltenFoundryLogic.canBurnMoltenLatexAsFuel(250, 250));
        assertFalse(MoltenFoundryLogic.canBurnMoltenLatexAsFuel(349, 250));
        assertTrue(MoltenFoundryLogic.canBurnMoltenLatexAsFuel(350, 250));
        assertTrue(MoltenFoundryLogic.canBurnMoltenLatexAsFuel(8000, 500));

        // Crucible temperature progression: ambient 20 -> smelting at 300 -> 2x superheat at 1200 -> cap 1600
        int heat = MoltenFoundryLogic.AMBIENT_HEAT;
        assertFalse(MoltenFoundryLogic.isAtSmeltingTemperature(heat));
        assertEquals(0, MoltenFoundryLogic.computeSmeltSpeedStep(heat));

        for (int t = 0; t < 35; t++) {
            heat = MoltenFoundryLogic.stepCrucibleHeat(heat, true);
        }
        assertEquals(300, heat);
        assertTrue(MoltenFoundryLogic.isAtSmeltingTemperature(heat));
        assertEquals(1, MoltenFoundryLogic.computeSmeltSpeedStep(heat));

        for (int t = 0; t < 200; t++) {
            heat = MoltenFoundryLogic.stepCrucibleHeat(heat, true);
        }
        assertEquals(MoltenFoundryLogic.MAX_HEAT, heat);
        assertEquals(2, MoltenFoundryLogic.computeSmeltSpeedStep(heat));

        // Cooling returns cleanly to ambient without going below 20°C
        for (int t = 0; t < 1000; t++) {
            heat = MoltenFoundryLogic.stepCrucibleHeat(heat, false);
        }
        assertEquals(MoltenFoundryLogic.AMBIENT_HEAT, heat);
    }

    @Test
    void steelLaminatorResolvesDryAndWetRecipesAndPressurizesCleanly() {
        List<SteelLaminatorLogic.LaminateRecipeSpec> builtins = SteelLaminatorLogic.getBuiltinRecipes();
        assertTrue(builtins.size() >= 24, "Expected >= 24 built-in laminating recipes, found " + builtins.size());

        // 1. Dry lamination: Ferro-Polymer Plate + Vulcanized Rubber (0 mB) -> Armored Rubber-Steel Plate x2
        Optional<SteelLaminatorLogic.LaminateRecipeSpec> dryFwd = SteelLaminatorLogic.resolveBuiltinRecipe(
                "latexcraft:ferro_polymer_plate", "latexcraft:vulcanized_rubber", 0);
        Optional<SteelLaminatorLogic.LaminateRecipeSpec> dryRev = SteelLaminatorLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanized_rubber", "latexcraft:ferro_polymer_plate", 0);
        assertTrue(dryFwd.isPresent());
        assertTrue(dryRev.isPresent());
        assertEquals("latexcraft:steel_laminator_armored_plate", dryFwd.get().outputId());
        assertEquals(2, dryFwd.get().outputCount());

        // 2. Wet lamination: Aether-Elastomer + Ballistic Mesh + 500 mB liquid latex -> Boss-Tier Armor Lining x2
        assertTrue(SteelLaminatorLogic.resolveBuiltinRecipe(
                "latexcraft:aether_elastomer_ingot", "latexcraft:steel_laminator_ballistic_mesh", 499).isEmpty());
        Optional<SteelLaminatorLogic.LaminateRecipeSpec> boss = SteelLaminatorLogic.resolveBuiltinRecipe(
                "latexcraft:aether_elastomer_ingot", "latexcraft:steel_laminator_ballistic_mesh", 500);
        assertTrue(boss.isPresent());
        assertEquals("latexcraft:steel_laminator_boss_armor_lining", boss.get().outputId());
        assertEquals(2, boss.get().outputCount());

        // 3. Hydraulic pressure ramp: 0 -> 200 Bar threshold -> 850 Bar 2x overdrive -> 1000 Bar cap -> 0 decay
        int pressure = 0;
        assertFalse(SteelLaminatorLogic.isPressurizedForBonding(pressure));
        assertEquals(0, SteelLaminatorLogic.computePressSpeedStep(pressure));

        for (int t = 0; t < 17; t++) {
            pressure = SteelLaminatorLogic.stepPressure(pressure, true);
        }
        assertTrue(SteelLaminatorLogic.isPressurizedForBonding(pressure));
        assertEquals(1, SteelLaminatorLogic.computePressSpeedStep(pressure));

        for (int t = 0; t < 100; t++) {
            pressure = SteelLaminatorLogic.stepPressure(pressure, true);
        }
        assertEquals(SteelLaminatorLogic.MAX_PRESSURE, pressure);
        assertEquals(2, SteelLaminatorLogic.computePressSpeedStep(pressure));

        for (int t = 0; t < 400; t++) {
            pressure = SteelLaminatorLogic.stepPressure(pressure, false);
        }
        assertEquals(0, pressure);
    }

    @Test
    void nbtClampingAndContainerData16BitSafetyAreEnforcedInCode() throws IOException {
        // Every synced ContainerData ceiling MUST stay <= Short.MAX_VALUE (32767)
        assertTrue(MoltenFoundryLogic.TANK_CAPACITY_MB <= Short.MAX_VALUE);
        assertTrue(MoltenFoundryLogic.ENERGY_CAPACITY_FE <= Short.MAX_VALUE);
        assertTrue(MoltenFoundryLogic.MAX_HEAT <= Short.MAX_VALUE);
        assertTrue(SteelLaminatorLogic.TANK_CAPACITY_MB <= Short.MAX_VALUE);
        assertTrue(SteelLaminatorLogic.ENERGY_CAPACITY_FE <= Short.MAX_VALUE);
        assertTrue(SteelLaminatorLogic.MAX_PRESSURE <= Short.MAX_VALUE);

        // Corrupt NBT clamp boundaries
        assertEquals(0, MoltenFoundryLogic.clampFluid(Integer.MIN_VALUE, MoltenFoundryLogic.TANK_CAPACITY_MB));
        assertEquals(MoltenFoundryLogic.TANK_CAPACITY_MB,
                MoltenFoundryLogic.clampFluid(Integer.MAX_VALUE, MoltenFoundryLogic.TANK_CAPACITY_MB));
        assertEquals(MoltenFoundryLogic.AMBIENT_HEAT, MoltenFoundryLogic.clampHeat(-999));
        assertEquals(MoltenFoundryLogic.MAX_HEAT, MoltenFoundryLogic.clampHeat(99999));
        assertEquals(Short.MAX_VALUE, MoltenFoundryLogic.clampBurnTime(Integer.MAX_VALUE));
        assertEquals(0.0F, MoltenFoundryLogic.sanitizeExperience(Float.NaN), 1e-6F);

        assertEquals(0, SteelLaminatorLogic.clampFluid(-500, SteelLaminatorLogic.TANK_CAPACITY_MB));
        assertEquals(SteelLaminatorLogic.TANK_CAPACITY_MB,
                SteelLaminatorLogic.clampFluid(99999, SteelLaminatorLogic.TANK_CAPACITY_MB));
        assertEquals(0, SteelLaminatorLogic.clampPressure(-100));
        assertEquals(SteelLaminatorLogic.MAX_PRESSURE, SteelLaminatorLogic.clampPressure(9999));
        assertEquals(0.0F, SteelLaminatorLogic.sanitizeExperience(Float.POSITIVE_INFINITY), 1e-6F);

        // Verify both BlockEntities actually perform MC 26.4 ValueInput corrupt-fluid sanitization & missing-tag reset
        String foundryBe = Files.readString(mainJavaDir.resolve("MoltenFoundryBlockEntity.java"), StandardCharsets.UTF_8);
        assertTrue(foundryBe.contains("!ModFoundryLaminatorV3.isMoltenLatexFluid(stored)"));
        assertTrue(foundryBe.contains("this.moltenTank.set(0, FluidResource.EMPTY, 0)"));
        assertTrue(foundryBe.contains("this.energyStorage.set(0)"));

        String lamBe = Files.readString(mainJavaDir.resolve("SteelLaminatorBlockEntity.java"), StandardCharsets.UTF_8);
        assertTrue(lamBe.contains("!IndustrialForegoingCompat.isLatexFluid(stored)"));
        assertTrue(lamBe.contains("this.fluidTank.set(0, FluidResource.EMPTY, 0)"));
        assertTrue(lamBe.contains("this.energyStorage.set(0)"));
    }

    @Test
    void commonFoundryClassesAreStrictlyDedicatedServerAndSoftCompatSafe() throws IOException {
        List<Path> commonFiles;
        try (Stream<Path> walk = Files.list(mainJavaDir)) {
            commonFiles = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".java"))
                    .toList();
        }
        assertTrue(commonFiles.size() >= 14, "Expected >= 14 common Java files in foundry package");

        for (Path javaFile : commonFiles) {
            String src = Files.readString(javaFile, StandardCharsets.UTF_8);
            String name = javaFile.getFileName().toString();
            assertFalse(src.contains("import net.minecraft.client."),
                    name + " must not import net.minecraft.client.*");
            assertFalse(src.contains("import com.mojang.blaze3d."),
                    name + " must not import Blaze3D");
            assertFalse(src.contains("import mezz.jei."),
                    name + " must not import mezz.jei.*");
            assertFalse(src.contains("import com.latexcraft.v3.machine.foundry.client."),
                    name + " must not reference client subpackage");
        }

        // ClientRecipeCache (@EventBusSubscriber) must also have zero mezz.jei.* imports
        String cacheSrc = Files.readString(
                mainJavaDir.resolve("client/FoundryLaminatorClientRecipeCache.java"), StandardCharsets.UTF_8);
        assertFalse(cacheSrc.contains("import mezz.jei."), "ClientRecipeCache must not import mezz.jei.*");
        assertFalse(cacheSrc.contains("mezz.jei.api"), "ClientRecipeCache must not reference mezz.jei.api");
    }

    @Test
    void allFoundryAndLaminatorLabPbrMapsAndGuisPassStrictStudioInvariants() throws IOException {
        Path blockTexDir = assetsDir.resolve("textures/block");
        int checked = 0;
        try (Stream<Path> walk = Files.list(blockTexDir)) {
            for (Path p : walk.filter(Files::isRegularFile).sorted().toList()) {
                String name = p.getFileName().toString();
                if ((!name.startsWith("molten_foundry_") && !name.startsWith("steel_laminator_"))
                        || !name.endsWith(".png") || name.endsWith("_n.png") || name.endsWith("_s.png")) {
                    continue;
                }
                checked++;
                String stem = name.substring(0, name.length() - 4);
                BufferedImage diff = ImageIO.read(p.toFile());
                BufferedImage norm = ImageIO.read(blockTexDir.resolve(stem + "_n.png").toFile());
                BufferedImage spec = ImageIO.read(blockTexDir.resolve(stem + "_s.png").toFile());
                assertNotNull(diff, "Unreadable diffuse: " + stem);
                assertNotNull(norm, "Missing/unreadable _n: " + stem);
                assertNotNull(spec, "Missing/unreadable _s: " + stem);
                assertEquals(diff.getWidth(), norm.getWidth());
                assertEquals(diff.getHeight(), norm.getHeight());
                assertEquals(diff.getWidth(), spec.getWidth());
                assertEquals(diff.getHeight(), spec.getHeight());

                int w = norm.getWidth();
                int h = norm.getHeight();
                int n = w * h;
                double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
                for (int y = 0; y < h; y++) {
                    for (int x = 0; x < w; x++) {
                        int nArgb = norm.getRGB(x, y);
                        int na = (nArgb >>> 24) & 0xFF;
                        int nr = (nArgb >>> 16) & 0xFF;
                        int ng = (nArgb >>> 8) & 0xFF;
                        int nb = nArgb & 0xFF;
                        assertTrue(nr >= 90 && nr <= 166, stem + "_n R out of [90,166]: " + nr);
                        assertTrue(ng >= 90 && ng <= 166, stem + "_n G out of [90,166]: " + ng);
                        assertTrue(nb >= 128, stem + "_n AO B < 128: " + nb);
                        assertTrue(na >= 1, stem + "_n POM A < 1");
                        sumR += nr;
                        sumG += ng;
                        sumR2 += (double) nr * nr;
                        sumG2 += (double) ng * ng;

                        int sArgb = spec.getRGB(x, y);
                        int sa = (sArgb >>> 24) & 0xFF;
                        int sr = (sArgb >>> 16) & 0xFF;
                        int sg = (sArgb >>> 8) & 0xFF;
                        assertTrue(sa >= 1, stem + "_s zero alpha");
                        assertTrue(sg < 255, stem + "_s G == 255");
                        if (sg >= 230) {
                            assertTrue(sr <= 210, stem + "_s foil metal R=" + sr);
                        } else {
                            assertTrue(sr <= 245, stem + "_s dielectric R=" + sr);
                        }

                        int dArgb = diff.getRGB(x, y);
                        if (((dArgb >>> 24) & 0xFF) == 0) {
                            assertEquals(0, dArgb & 0x00FFFFFF, stem + " transparent RGB leak");
                            assertEquals(255, sa, stem + "_s emissive on transparent pixel");
                        }
                    }
                }
                double meanR = sumR / n;
                double meanG = sumG / n;
                double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - meanR * meanR));
                double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - meanG * meanG));
                assertTrue(stdR >= 0.8 || stdG >= 0.8, stem + "_n flat normal map");
                assertTrue(stdR <= 16.0 && stdG <= 16.0, stem + "_n noisy normal map");
                assertTrue(Math.abs(meanR - 127.5) <= 4.0 && Math.abs(meanG - 127.5) <= 4.0,
                        stem + "_n mean drift");
            }
        }
        assertEquals(17, checked, "Expected all 17 Foundry & Laminator block LabPBR triplets");

        // Zero transparent RGB leaks across both GUI atlases and all 12 item icons
        for (String gui : List.of("molten_foundry_gui.png", "steel_laminator_gui.png")) {
            assertZeroTransparentRgbLeaks(assetsDir.resolve("textures/gui/" + gui));
        }
        for (String itemId : FoundryLaminatorIds.ALL_CRAFTED_ITEM_IDS) {
            assertZeroTransparentRgbLeaks(assetsDir.resolve("textures/item/" + itemId + ".png"));
        }
    }

    private static void assertZeroTransparentRgbLeaks(Path png) throws IOException {
        BufferedImage img = ImageIO.read(png.toFile());
        assertNotNull(img, "Unreadable PNG: " + png);
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        for (int argb : px) {
            if (((argb >>> 24) & 0xFF) == 0) {
                assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in " + png.getFileName());
            }
        }
    }

    @Test
    void jsonRecipesCoverAtLeast16PerMachineWithZeroDuplicates() throws IOException {
        Path recipeDir = dataDir.resolve("recipe");
        int foundryCount = 0;
        int laminatorCount = 0;
        Set<String> foundryKeys = new HashSet<>();
        Set<String> laminatorKeys = new HashSet<>();

        try (Stream<Path> walk = Files.list(recipeDir)) {
            for (Path f : walk.filter(p -> p.getFileName().toString().endsWith(".json")).toList()) {
                String fname = f.getFileName().toString();
                if (!fname.startsWith("molten_foundry_") && !fname.startsWith("steel_laminator_")) {
                    continue;
                }
                JsonObject obj = parseNoBom(f);
                String type = obj.get("type").getAsString();
                if ("latexcraft:molten_alloying".equals(type)) {
                    foundryCount++;
                    String a = obj.get("primary").getAsString();
                    String b = obj.has("secondary") ? obj.get("secondary").getAsString() : "";
                    String ordered = a.compareTo(b) <= 0 ? (a + "|" + b) : (b + "|" + a);
                    int mb = obj.has("fluid_amount") ? obj.get("fluid_amount").getAsInt() : 250;
                    assertTrue(foundryKeys.add(ordered + "|" + mb), "Duplicate molten_alloying tuple in " + fname);
                    assertTrue(obj.getAsJsonObject("result").has("id"));
                } else if ("latexcraft:laminating".equals(type)) {
                    laminatorCount++;
                    String a = obj.get("base").getAsString();
                    String b = obj.get("layer").getAsString();
                    String ordered = a.compareTo(b) <= 0 ? (a + "|" + b) : (b + "|" + a);
                    int mb = obj.has("fluid_amount") ? obj.get("fluid_amount").getAsInt() : 0;
                    assertTrue(laminatorKeys.add(ordered + "|" + mb), "Duplicate laminating tuple in " + fname);
                    assertTrue(obj.getAsJsonObject("result").has("id"));
                }
            }
        }

        assertTrue(foundryCount >= 16, "Expected >= 16 molten_alloying JSON recipes, found " + foundryCount);
        assertTrue(laminatorCount >= 16, "Expected >= 16 laminating JSON recipes, found " + laminatorCount);
        assertTrue(Files.isRegularFile(recipeDir.resolve("molten_foundry_machine_craft.json")));
        assertTrue(Files.isRegularFile(recipeDir.resolve("steel_laminator_machine_craft.json")));
    }

    @Test
    void blockModelsBlockstatesLootTablesGuisItemsAndFragmentAreCompleteAndValid() throws IOException {
        // 1. Multi-part 3D block models (>= 20 elements each, all texture refs exist on disk)
        for (String modelName : List.of(
                "molten_foundry_off", "molten_foundry_on", "steel_laminator_off", "steel_laminator_on")) {
            Path mp = assetsDir.resolve("models/block/" + modelName + ".json");
            JsonObject obj = parseNoBom(mp);
            assertTrue(obj.getAsJsonArray("elements").size() >= 20,
                    modelName + " should be a detailed multi-part 3D model (>= 20 elements)");
            for (Map.Entry<String, JsonElement> te : obj.getAsJsonObject("textures").entrySet()) {
                String ref = te.getValue().getAsString();
                assertTrue(ref.startsWith("latexcraft:block/"));
                String stem = ref.substring("latexcraft:block/".length());
                assertTrue(Files.isRegularFile(assetsDir.resolve("textures/block/" + stem + ".png")), "Missing diffuse: " + stem);
                assertTrue(Files.isRegularFile(assetsDir.resolve("textures/block/" + stem + "_n.png")), "Missing _n: " + stem);
                assertTrue(Files.isRegularFile(assetsDir.resolve("textures/block/" + stem + "_s.png")), "Missing _s: " + stem);
            }
        }

        // 2. Blockstates + MC 26.4 strict loot tables (singular condition + random_sequence)
        for (String blockId : FoundryLaminatorIds.MACHINE_BLOCK_IDS) {
            JsonObject bs = parseNoBom(assetsDir.resolve("blockstates/" + blockId + ".json"));
            assertEquals(8, bs.getAsJsonObject("variants").size(), blockId + " must have 8 facing*lit variants");

            Path lt = dataDir.resolve("loot_table/blocks/" + blockId + ".json");
            String rawLt = Files.readString(lt, StandardCharsets.UTF_8);
            assertFalse(rawLt.contains("\"conditions\"") || rawLt.contains("\"functions\""));
            JsonObject ltObj = parseNoBom(lt);
            assertTrue(ltObj.has("random_sequence"));
        }

        // 3. All 14 MC 26.4 items/*.json + models/item/*.json + 12 item PNGs + 2 GUIs
        for (String id : FoundryLaminatorIds.ALL_CREATIVE_ITEM_IDS) {
            assertTrue(Files.isRegularFile(assetsDir.resolve("items/" + id + ".json")), "Missing items/" + id);
            assertTrue(Files.isRegularFile(assetsDir.resolve("models/item/" + id + ".json")), "Missing models/item/" + id);
        }
        for (String itemId : FoundryLaminatorIds.ALL_CRAFTED_ITEM_IDS) {
            BufferedImage img = ImageIO.read(assetsDir.resolve("textures/item/" + itemId + ".png").toFile());
            assertNotNull(img, "Unreadable item icon: " + itemId);
            assertEquals(32, img.getWidth());
            assertEquals(32, img.getHeight());
        }
        for (String gui : List.of("molten_foundry_gui.png", "steel_laminator_gui.png")) {
            BufferedImage img = ImageIO.read(assetsDir.resolve("textures/gui/" + gui).toFile());
            assertNotNull(img, "Unreadable GUI atlas: " + gui);
            assertEquals(256, img.getWidth());
            assertEquals(256, img.getHeight());
        }

        // 4. V3 fragment exists with 100% lang_en <-> lang_it key parity
        JsonObject frag = parseNoBom(projectRoot.resolve("tools/v3_fragments/lc1_mach_fnd_lam.json"));
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "Fragment lang_en and lang_it keys must match 1:1");
        assertTrue(en.size() >= 45, "Expected complete localization coverage in fragment");
    }

    private static JsonObject parseNoBom(Path file) throws IOException {
        byte[] raw = Files.readAllBytes(file);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + file);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
