package com.latexcraft.v3.machine.vulcanizer;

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
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for the V3 Industrial Vulcanizer and High-Pressure
 * Polymer Extruder covering recipe matching, fluid/catalyst/pressure/heat consumption simulation,
 * NBT persistence clamping &amp; 16-bit sync invariants, dedicated-server side-safety, 3D model /
 * LabPBR / GUI / audio assets, and V3 fragment integrity.
 */
class VulcanizerExtruderV3Test {

    private static Path resolveModRoot() {
        Path start = Path.of("").toAbsolutePath().normalize();
        for (Path cursor = start; cursor != null; cursor = cursor.getParent()) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/java"))) {
                return cursor;
            }
            Path nested = cursor.resolve("port/mods-src/latexcraft");
            if (Files.isRegularFile(nested.resolve("build.gradle"))
                    && Files.isDirectory(nested.resolve("src/main/java"))) {
                return nested;
            }
        }
        throw new IllegalStateException("Could not locate latexcraft mod root from " + start);
    }

    @Test
    void industrialVulcanizerRecipeMatchingFluidHeatAndCatalysts() {
        List<IndustrialVulcanizerLogic.RecipeSpec> recipes = IndustrialVulcanizerLogic.getBuiltinRecipes();
        assertTrue(recipes.size() >= 15, "Industrial Vulcanizer must have >= 15 built-in recipes");

        // 1) Molten-cured Reinforced Elastomer Plate requires molten latex AND heat >= 500 C
        Optional<IndustrialVulcanizerLogic.RecipeSpec> moltenPlateCold =
                IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                        "latexcraft:vulcanizer_rubber_sheet",
                        "latexcraft:chrome_ferrite_ingot",
                        IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                        500,
                        499
                );
        // At 499 C, falls through to standard liquid/any elastomer plate (minHeat=300)
        assertTrue(moltenPlateCold.isPresent());
        assertEquals("vulcanizer_industrial_elastomer_plate", moltenPlateCold.get().id());

        Optional<IndustrialVulcanizerLogic.RecipeSpec> moltenPlateHot =
                IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                        "latexcraft:vulcanizer_rubber_sheet",
                        "latexcraft:chrome_ferrite_ingot",
                        IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                        500,
                        500
                );
        assertTrue(moltenPlateHot.isPresent());
        assertEquals("vulcanizer_industrial_elastomer_plate_molten", moltenPlateHot.get().id());
        assertEquals(2, moltenPlateHot.get().outputCount());
        assertEquals(500, moltenPlateHot.get().fluidCostMb());

        // Preheating resolver must still detect the molten recipe while cold so coils ignite!
        Optional<IndustrialVulcanizerLogic.RecipeSpec> preheatMatch =
                IndustrialVulcanizerLogic.resolveBuiltinRecipeForPreheating(
                        "latexcraft:vulcanizer_rubber_sheet",
                        "latexcraft:chrome_ferrite_ingot",
                        IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                        500
                );
        assertTrue(preheatMatch.isPresent());
        assertEquals("vulcanizer_industrial_elastomer_plate_molten", preheatMatch.get().id());

        // 2) Molten-only portal frame recipe must reject cold liquid latex
        Optional<IndustrialVulcanizerLogic.RecipeSpec> portalColdLatex =
                IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                        "minecraft:crying_obsidian",
                        "latexcraft:vulcanizer_hardened_core",
                        IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX,
                        1000,
                        750
                );
        assertTrue(portalColdLatex.isEmpty(), "Molten-only recipe must reject cold liquid latex");

        Optional<IndustrialVulcanizerLogic.RecipeSpec> portalMolten =
                IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                        "minecraft:crying_obsidian",
                        "latexcraft:vulcanizer_hardened_core",
                        IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                        1000,
                        650
                );
        assertTrue(portalMolten.isPresent());
        assertEquals("latexcraft:vulcanized_portal_frame", portalMolten.get().outputId());

        // 3) Hardened Latex Core with Vulcanite / Cinnabar catalysts
        Optional<IndustrialVulcanizerLogic.RecipeSpec> hardenedCore =
                IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                        "latexcraft:vulcanized_rubber",
                        "latexcraft:vulcanite_dust",
                        IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX,
                        500,
                        250
                );
        assertTrue(hardenedCore.isPresent());
        assertEquals("latexcraft:vulcanizer_hardened_core", hardenedCore.get().outputId());

        // Insufficient fluid (<500 mB) must fail to match
        assertTrue(IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanized_rubber",
                "latexcraft:vulcanite_dust",
                IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX,
                499,
                300
        ).isEmpty());

        // 4) Fluid classification & IF compat gating
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                IndustrialVulcanizerLogic.classifyFluidId("latexcraft:molten_latex", false));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX,
                IndustrialVulcanizerLogic.classifyFluidId("latexcraft:liquid_latex", false));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_BLACK_LATEX,
                IndustrialVulcanizerLogic.classifyFluidId("latexcraft:black_liquid_latex", false));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_GOO,
                IndustrialVulcanizerLogic.classifyFluidId("latexcraft:liquid_goo", false));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_EMPTY,
                IndustrialVulcanizerLogic.classifyFluidId("industrialforegoing:latex", false));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_LIQUID_LATEX,
                IndustrialVulcanizerLogic.classifyFluidId("industrialforegoing:latex", true));
        assertEquals(IndustrialVulcanizerLogic.FLUID_KIND_EMPTY,
                IndustrialVulcanizerLogic.classifyFluidId("minecraft:water", true));
    }

    @Test
    void polymerExtruderRecipeMatchingAndHydraulicPressureMechanics() {
        List<PolymerExtruderLogic.RecipeSpec> recipes = PolymerExtruderLogic.getBuiltinRecipes();
        assertTrue(recipes.size() >= 15, "Polymer Extruder must have >= 15 built-in recipes");

        // 1) Armored Latex Tubing from vulcanized rubber sheet + chrome_ferrite_ingot (minPressure=300)
        assertTrue(PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanizer_rubber_sheet", "latexcraft:chrome_ferrite_ingot", 299).isEmpty());
        Optional<PolymerExtruderLogic.RecipeSpec> tubing = PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanizer_rubber_sheet", "latexcraft:chrome_ferrite_ingot", 300);
        assertTrue(tubing.isPresent());
        assertEquals("latexcraft:polymer_extruder_tubing", tubing.get().outputId());
        assertEquals(3, tubing.get().outputCount());

        // Pressurizing lookup must detect recipe even at 0 bar so pump spins up!
        Optional<PolymerExtruderLogic.RecipeSpec> spinUp = PolymerExtruderLogic.resolveBuiltinRecipeForPressurizing(
                "latexcraft:vulcanizer_rubber_sheet", "latexcraft:chrome_ferrite_ingot");
        assertTrue(spinUp.isPresent());
        assertEquals(tubing.get().id(), spinUp.get().id());

        // 2) Latex-Insulated Cable
        Optional<PolymerExtruderLogic.RecipeSpec> cable = PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanized_rubber", "minecraft:copper_ingot", 150);
        assertTrue(cable.isPresent());
        assertEquals("latexcraft:polymer_extruder_cable", cable.get().outputId());
        assertEquals(4, cable.get().outputCount());

        // 3) Weapon Chassis & Armor Lining require high pressure (550 / 600 bar)
        assertTrue(PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanizer_elastomer_plate", "latexcraft:rubber_steel_ingot", 549).isEmpty());
        Optional<PolymerExtruderLogic.RecipeSpec> chassis = PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanizer_elastomer_plate", "latexcraft:rubber_steel_ingot", 550);
        assertTrue(chassis.isPresent());
        assertEquals("latexcraft:polymer_extruder_weapon_chassis", chassis.get().outputId());

        Optional<PolymerExtruderLogic.RecipeSpec> armorLining = PolymerExtruderLogic.resolveBuiltinRecipe(
                "latexcraft:vulcanizer_elastomer_plate", "latexcraft:vulcanizer_hardened_core", 600);
        assertTrue(armorLining.isPresent());
        assertEquals("latexcraft:polymer_extruder_armor_plate", armorLining.get().outputId());

        // 4) Hydraulic pressure build-up, decay, and overdrive speed step
        int p = 0;
        for (int t = 0; t < 150; t++) {
            p = PolymerExtruderLogic.stepPressure(p, true);
        }
        assertEquals(PolymerExtruderLogic.MAX_PRESSURE, p, "Powered extruder must reach max pressure");
        assertTrue(PolymerExtruderLogic.computeProgressStep(p, 0) > 1, "Overdrive >= 800 bar accelerates extrusion");

        int decayed = PolymerExtruderLogic.stepPressure(p, false);
        assertEquals(PolymerExtruderLogic.MAX_PRESSURE - PolymerExtruderLogic.PRESSURE_DECAY_PER_TICK, decayed);
        assertEquals(0, PolymerExtruderLogic.stepPressure(1, false));
    }

    @Test
    void fluidCatalystConsumptionAndThermalOverdriveSimulation() {
        // Simulate 4 complete Industrial Vulcanizer cycles with molten latex + carbon-black catalyst
        int tankMb = 2_000;
        int catalystCount = 4;
        int heat = IndustrialVulcanizerLogic.AMBIENT_HEAT;
        int producedRubber = 0;

        // Warm up chamber with molten latex present
        for (int tick = 0; tick < 100; tick++) {
            heat = IndustrialVulcanizerLogic.stepHeat(heat, true, true);
        }
        assertTrue(heat >= IndustrialVulcanizerLogic.OVERDRIVE_HEAT_THRESHOLD,
                "Powered molten autoclave must reach overdrive heat (>=750 C)");

        // Execute 4 curing cycles consuming 500 mB molten latex + 1 carbon_black_dust each
        for (int cycle = 0; cycle < 4; cycle++) {
            Optional<IndustrialVulcanizerLogic.RecipeSpec> spec = IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                    null,
                    "latexcraft:carbon_black_dust",
                    IndustrialVulcanizerLogic.FLUID_KIND_MOLTEN_LATEX,
                    tankMb,
                    heat
            );
            assertTrue(spec.isPresent(), "Cycle " + cycle + " must match molten vulcanized rubber recipe");
            assertTrue(IndustrialVulcanizerLogic.canAcceptOutput(
                    "latexcraft:vulcanized_rubber", producedRubber, 64,
                    spec.get().outputId(), spec.get().outputCount()));

            tankMb -= spec.get().fluidCostMb();
            if (spec.get().consumesCatalyst()) {
                catalystCount--;
            }
            producedRubber += spec.get().outputCount();
        }

        assertEquals(0, tankMb, "Tank should be cleanly drained after 4x 500 mB cycles");
        assertEquals(0, catalystCount, "All 4 catalysts should be consumed");
        assertEquals(20, producedRubber, "4 molten cycles x 5 vulcanized_rubber = 20");

        // 5th cycle must NOT match with empty tank
        assertTrue(IndustrialVulcanizerLogic.resolveBuiltinRecipe(
                null,
                "latexcraft:carbon_black_dust",
                IndustrialVulcanizerLogic.FLUID_KIND_EMPTY,
                tankMb,
                heat
        ).isEmpty());

        // Cooling with molten latex still present holds insulated baseline (360 C), without cools to 20 C
        int cooledWithMolten = heat;
        for (int t = 0; t < 500; t++) {
            cooledWithMolten = IndustrialVulcanizerLogic.stepHeat(cooledWithMolten, false, true);
        }
        assertEquals(IndustrialVulcanizerLogic.MOLTEN_BASELINE_HEAT, cooledWithMolten);

        int cooledEmpty = cooledWithMolten;
        for (int t = 0; t < 500; t++) {
            cooledEmpty = IndustrialVulcanizerLogic.stepHeat(cooledEmpty, false, false);
        }
        assertEquals(IndustrialVulcanizerLogic.AMBIENT_HEAT, cooledEmpty);
    }

    @Test
    void nbtPersistenceClampingAndSixteenBitContainerDataSafety() {
        // Verify ALL capacity/metric bounds fit inside signed 16-bit ContainerData short (<= 32767)
        assertTrue(IndustrialVulcanizerLogic.TANK_CAPACITY_MB <= Short.MAX_VALUE);
        assertTrue(IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE <= Short.MAX_VALUE);
        assertTrue(IndustrialVulcanizerLogic.MAX_HEAT <= Short.MAX_VALUE);
        assertTrue(PolymerExtruderLogic.ENERGY_CAPACITY_FE <= Short.MAX_VALUE);
        assertTrue(PolymerExtruderLogic.MAX_PRESSURE <= Short.MAX_VALUE);

        // Corrupt NBT clamping for Industrial Vulcanizer
        assertEquals(IndustrialVulcanizerLogic.AMBIENT_HEAT, IndustrialVulcanizerLogic.clampHeat(-999));
        assertEquals(IndustrialVulcanizerLogic.MAX_HEAT, IndustrialVulcanizerLogic.clampHeat(999_999));
        assertEquals(0, IndustrialVulcanizerLogic.clampFluid(-50, IndustrialVulcanizerLogic.TANK_CAPACITY_MB));
        assertEquals(8_000, IndustrialVulcanizerLogic.clampFluid(999_999, IndustrialVulcanizerLogic.TANK_CAPACITY_MB));
        assertEquals(0, IndustrialVulcanizerLogic.clampEnergy(-100, IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE));
        assertEquals(32_000, IndustrialVulcanizerLogic.clampEnergy(999_999, IndustrialVulcanizerLogic.ENERGY_CAPACITY_FE));
        assertEquals(IndustrialVulcanizerLogic.DEFAULT_COOK_TIME, IndustrialVulcanizerLogic.clampCookTime(0));
        assertEquals(Short.MAX_VALUE, IndustrialVulcanizerLogic.clampCookTime(Integer.MAX_VALUE));
        assertEquals(0, IndustrialVulcanizerLogic.clampProgress(-10, 160));
        assertEquals(160, IndustrialVulcanizerLogic.clampProgress(999, 160));
        assertEquals(0.0F, IndustrialVulcanizerLogic.clampChance(Float.NaN), 1e-6F);
        assertEquals(1.0F, IndustrialVulcanizerLogic.clampChance(5.5F), 1e-6F);
        assertEquals(0.0F, IndustrialVulcanizerLogic.sanitizeExperience(Float.POSITIVE_INFINITY), 1e-6F);

        // Corrupt NBT clamping for Polymer Extruder
        assertEquals(0, PolymerExtruderLogic.clampPressure(-250));
        assertEquals(1_000, PolymerExtruderLogic.clampPressure(50_000));
        assertEquals(0, PolymerExtruderLogic.clampEnergy(-1, PolymerExtruderLogic.ENERGY_CAPACITY_FE));
        assertEquals(32_000, PolymerExtruderLogic.clampEnergy(100_000, PolymerExtruderLogic.ENERGY_CAPACITY_FE));
        assertEquals(PolymerExtruderLogic.DEFAULT_EXTRUSION_TIME, PolymerExtruderLogic.clampExtrusionTime(-5));
        assertEquals(140, PolymerExtruderLogic.clampProgress(999, 140));
        assertEquals(0.0F, PolymerExtruderLogic.clampChance(-0.2F), 1e-6F);
        assertEquals(0.0F, PolymerExtruderLogic.sanitizeExperience(-3.0F), 1e-6F);

        // Output stacking boundary checks
        assertTrue(PolymerExtruderLogic.canAcceptOutput("latexcraft:polymer_extruder_cable", 60, 64, "latexcraft:polymer_extruder_cable", 4));
        assertFalse(PolymerExtruderLogic.canAcceptOutput("latexcraft:polymer_extruder_cable", 61, 64, "latexcraft:polymer_extruder_cable", 4));
        assertFalse(PolymerExtruderLogic.canAcceptOutput("latexcraft:polymer_extruder_tubing", 1, 64, "latexcraft:polymer_extruder_cable", 4));
    }

    @Test
    void dedicatedServerSideSafetyNoClientOrJeiLeaksInCommonPackage() throws IOException {
        Path pkgRoot = resolveModRoot()
                .resolve("src/main/java/com/latexcraft/v3/machine/vulcanizer");
        assertTrue(Files.isDirectory(pkgRoot), "Vulcanizer V3 package must exist");

        int commonChecked = 0;
        try (Stream<Path> walk = Files.walk(pkgRoot)) {
            List<Path> javaFiles = walk.filter(p -> p.toString().endsWith(".java")).toList();
            assertTrue(javaFiles.size() >= 18, "Expected full suite of common/client/JEI Java files");
            for (Path file : javaFiles) {
                String rel = pkgRoot.relativize(file).toString().replace('\\', '/');
                String src = Files.readString(file, StandardCharsets.UTF_8);
                boolean isClient = rel.startsWith("client/") || rel.contains("/client/");
                boolean isJei = rel.startsWith("client/jei/");

                if (!isClient) {
                    assertFalse(src.contains("import net.minecraft.client."),
                            "Dedicated-server unsafe client import in " + rel);
                    assertFalse(src.contains("import com.mojang.blaze3d."),
                            "Dedicated-server unsafe blaze3d import in " + rel);
                    assertFalse(src.contains("com.latexcraft.v3.machine.vulcanizer.client."),
                            "Common class must not reference .client package: " + rel);
                    commonChecked++;
                }
                if (!isJei) {
                    assertFalse(src.contains("import mezz.jei."),
                            "Non-JEI class must not hard-depend on mezz.jei: " + rel);
                } else {
                    assertFalse(src.contains("@EventBusSubscriber"),
                            "JEI plugin class must not carry @EventBusSubscriber: " + rel);
                }
            }
        }
        assertTrue(commonChecked >= 12, "Verified at least 12 common/server-safe Java classes");
    }

    @Test
    void assetsRecipesModelsGuisSoundsAndFragmentAreCompleteAndValid() throws IOException {
        Path modRoot = resolveModRoot();
        Path assets = modRoot.resolve("src/main/resources/assets/latexcraft");
        Path data = modRoot.resolve("src/main/resources/data/latexcraft");

        // 1) Verify >= 15 industrial_vulcanizing + >= 15 extruding JSON recipes
        int vulcCount = 0;
        int extCount = 0;
        try (Stream<Path> files = Files.list(data.resolve("recipe"))) {
            for (Path p : files.filter(f -> f.toString().endsWith(".json")).toList()) {
                String name = p.getFileName().toString();
                if (!name.startsWith("vulcanizer_industrial_") && !name.startsWith("polymer_extruder_")) {
                    continue;
                }
                JsonObject obj = JsonParser.parseString(Files.readString(p, StandardCharsets.UTF_8)).getAsJsonObject();
                String type = obj.get("type").getAsString();
                if ("latexcraft:industrial_vulcanizing".equals(type)) {
                    vulcCount++;
                    assertNotNull(obj.get("result"), "Missing result in " + name);
                } else if ("latexcraft:extruding".equals(type)) {
                    extCount++;
                    assertNotNull(obj.get("polymer"), "Missing polymer in " + name);
                    assertNotNull(obj.get("result"), "Missing result in " + name);
                }
            }
        }
        assertTrue(vulcCount >= 15, "Expected >= 15 industrial_vulcanizing recipes, got " + vulcCount);
        assertTrue(extCount >= 15, "Expected >= 15 extruding recipes, got " + extCount);

        // 2) Verify non-primitive 3D block models (>= 30 elements) + every referenced texture + LabPBR trio
        for (String modelName : List.of(
                "vulcanizer_industrial", "vulcanizer_industrial_on",
                "polymer_extruder", "polymer_extruder_on")) {
            Path mp = assets.resolve("models/block/" + modelName + ".json");
            assertTrue(Files.isRegularFile(mp), "Missing block model " + modelName);
            JsonObject model = JsonParser.parseString(Files.readString(mp, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements);
            assertTrue(elements.size() >= 30, "Model " + modelName + " must be rich multi-element 3D (>=30 elements)");
            JsonObject textures = model.getAsJsonObject("textures");
            for (var entry : textures.entrySet()) {
                String texRef = entry.getValue().getAsString();
                assertTrue(texRef.startsWith("latexcraft:block/"), "Unexpected texture ref: " + texRef);
                String stem = texRef.substring("latexcraft:block/".length());
                assertTrue(Files.isRegularFile(assets.resolve("textures/block/" + stem + ".png")), "Missing " + stem + ".png");
                assertTrue(Files.isRegularFile(assets.resolve("textures/block/" + stem + "_n.png")), "Missing " + stem + "_n.png");
                assertTrue(Files.isRegularFile(assets.resolve("textures/block/" + stem + "_s.png")), "Missing " + stem + "_s.png");
            }
        }

        // 3) Verify 256x256 custom GUI textures
        for (String gui : List.of("vulcanizer_industrial_gui.png", "polymer_extruder_gui.png")) {
            Path gp = assets.resolve("textures/gui/" + gui);
            assertTrue(Files.isRegularFile(gp), "Missing GUI texture " + gui);
            BufferedImage img = ImageIO.read(gp.toFile());
            assertNotNull(img);
            assertEquals(256, img.getWidth(), gui + " width");
            assertEquals(256, img.getHeight(), gui + " height");
        }

        // 4) Verify blockstates, loot tables, item definitions, item models, component icons, and sounds
        for (String blockId : VulcanizerExtruderIds.MACHINE_BLOCK_IDS) {
            assertTrue(Files.isRegularFile(assets.resolve("blockstates/" + blockId + ".json")));
            assertTrue(Files.isRegularFile(assets.resolve("items/" + blockId + ".json")));
            assertTrue(Files.isRegularFile(assets.resolve("models/item/" + blockId + ".json")));
            Path lootPath = data.resolve("loot_table/blocks/" + blockId + ".json");
            assertTrue(Files.isRegularFile(lootPath));
            JsonObject loot = JsonParser.parseString(Files.readString(lootPath, StandardCharsets.UTF_8)).getAsJsonObject();
            assertEquals("latexcraft:blocks/" + blockId, loot.get("random_sequence").getAsString());
            JsonObject pool0 = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool0.has("condition"), "MC 26.4 loot table must use singular 'condition': " + blockId);
            assertEquals("minecraft:survives_explosion",
                    pool0.getAsJsonObject("condition").get("type").getAsString());
        }
        for (String itemId : VulcanizerExtruderIds.COMPONENT_ITEM_IDS) {
            assertTrue(Files.isRegularFile(assets.resolve("items/" + itemId + ".json")));
            assertTrue(Files.isRegularFile(assets.resolve("models/item/" + itemId + ".json")));
            assertTrue(Files.isRegularFile(assets.resolve("textures/item/" + itemId + ".png")));
        }
        for (String soundId : VulcanizerExtruderIds.SOUND_IDS) {
            Path ogg = assets.resolve("sounds/" + soundId + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing sound file " + soundId + ".ogg");
            assertTrue(Files.size(ogg) > 1024, "Sound file too small: " + soundId);
        }

        // 5) Verify fragment JSON: UTF-8 no BOM, 100% en/it parity, valid singular tags
        Path fragPath = modRoot.resolve("tools/v3_fragments/lc1_mach_vulc_ext.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing V3 fragment");
        byte[] raw = Files.readAllBytes(fragPath);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "Fragment must be UTF-8 without BOM");
        JsonObject frag = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        Set<String> enKeys = new HashSet<>(langEn.keySet());
        Set<String> itKeys = new HashSet<>(langIt.keySet());
        assertEquals(enKeys, itKeys, "Fragment lang_en and lang_it must have 100% key parity");
        assertTrue(enKeys.size() >= 40, "Expected rich localization coverage in fragment");

        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains(":blocks/") || tagKey.contains(":items/") || tagKey.contains(":fluids/"),
                    "MC 26.4 tags must use singular folders: " + tagKey);
            JsonElement arr = tags.get(tagKey);
            assertTrue(arr.isJsonArray() && !arr.getAsJsonArray().isEmpty());
        }
    }
}
