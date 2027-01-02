package com.latexcraft.v3.machine.refinery;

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
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for the LatexCraft V3 Refinery machines:
 * {@code polymer_centrifuge} (Polymer Centrifuge &amp; Ore Refinery) and
 * {@code curing_autoclave} (Pressurized Curing Autoclave).
 *
 * <p>Covers pure-Java RPM &amp; pressurization physics, 15-bit split FE ContainerData packing,
 * fluid classification &amp; matching, byproduct &amp; stacking invariants, built-in fallback
 * recipes, all 50 JSON recipes (covering all 12 new V3 minerals + all 8 vanilla dimension ores +
 * dual fluid separation + pressurized armor/weapon/boss infusions), 3D block models, LabPBR 1.3
 * textures, custom 256x256 GUIs, V3 fragment schema &amp; lang parity, and dedicated-server side safety.
 */
class CentrifugeAutoclaveV3Test {

    private static final Pattern FORMAT_PLACEHOLDER = Pattern.compile("%(?:\\d+\\$)?[\\-+ #0,(]*\\d*(?:\\.\\d+)?[a-zA-Z%]");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaRefineryRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
                javaRefineryRoot = cursor.resolve("src/main/java/com/latexcraft/v3/machine/refinery");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft project root");
    }

    // -------------------------------------------------------------------------
    // 1. Polymer Centrifuge Physics, RPM, Dual Outputs & Fallback Recipes
    // -------------------------------------------------------------------------

    @Test
    void centrifugeRpmSpinUpCoastDownAndProgressScaling() {
        assertEquals(0, PolymerCentrifugeLogic.clampRpm(-500));
        assertEquals(PolymerCentrifugeLogic.MAX_RPM, PolymerCentrifugeLogic.clampRpm(99_999));

        int rpm = 0;
        for (int t = 0; t < 50; t++) {
            rpm = PolymerCentrifugeLogic.stepRpm(rpm, true);
        }
        assertEquals(6_000, rpm, "50 ticks at +120 RPM/t should reach 6,000 operating RPM");

        for (int t = 0; t < 60; t++) {
            rpm = PolymerCentrifugeLogic.stepRpm(rpm, true);
        }
        assertEquals(PolymerCentrifugeLogic.MAX_RPM, rpm);

        // Coast down returns cleanly to 0
        for (int t = 0; t < 200; t++) {
            rpm = PolymerCentrifugeLogic.stepRpm(rpm, false);
        }
        assertEquals(0, rpm);

        // Progress increment tiers
        assertEquals(0, PolymerCentrifugeLogic.progressStepForRpm(1_000, 0L));
        assertEquals(1, PolymerCentrifugeLogic.progressStepForRpm(4_000, 0L));
        assertEquals(0, PolymerCentrifugeLogic.progressStepForRpm(4_000, 1L));
        assertEquals(1, PolymerCentrifugeLogic.progressStepForRpm(6_000, 1L));
        assertEquals(2, PolymerCentrifugeLogic.progressStepForRpm(12_000, 0L));
        assertEquals(1, PolymerCentrifugeLogic.progressStepForRpm(12_000, 1L));

        // Visual rotor speed is finite and increases strictly with RPM
        float idleRad = PolymerCentrifugeLogic.rotorAngularSpeedRadPerTick(0, false);
        float activeFallbackRad = PolymerCentrifugeLogic.rotorAngularSpeedRadPerTick(0, true);
        float maxRad = PolymerCentrifugeLogic.rotorAngularSpeedRadPerTick(PolymerCentrifugeLogic.MAX_RPM, true);
        assertEquals(0.0F, idleRad, 1.0e-6F);
        assertTrue(activeFallbackRad > 0.0F && maxRad > activeFallbackRad && Float.isFinite(maxRad));
    }

    @Test
    void centrifugeByproductChanceOutputFluidStackingAndFallbacks() {
        assertFalse(PolymerCentrifugeLogic.shouldGrantByproduct(0.0F, 0.0F));
        assertFalse(PolymerCentrifugeLogic.shouldGrantByproduct(Float.NaN, 0.0F));
        assertTrue(PolymerCentrifugeLogic.shouldGrantByproduct(1.0F, 0.9999F));
        assertTrue(PolymerCentrifugeLogic.shouldGrantByproduct(0.45F, 0.44F));
        assertFalse(PolymerCentrifugeLogic.shouldGrantByproduct(0.45F, 0.45F));

        // Item stacking guards
        assertTrue(PolymerCentrifugeLogic.canAcceptItemStack(null, 0, 64, "latexcraft:vulcanite_dust", 2));
        assertTrue(PolymerCentrifugeLogic.canAcceptItemStack("latexcraft:vulcanite_dust", 62, 64, "latexcraft:vulcanite_dust", 2));
        assertFalse(PolymerCentrifugeLogic.canAcceptItemStack("latexcraft:vulcanite_dust", 63, 64, "latexcraft:vulcanite_dust", 2));
        assertFalse(PolymerCentrifugeLogic.canAcceptItemStack("latexcraft:cinnabar_dust", 1, 64, "latexcraft:vulcanite_dust", 2));

        // Output fluid tank guards
        assertTrue(PolymerCentrifugeLogic.canAcceptOutputFluid("", 0, 8000, "latexcraft:white_liquid_latex", 500));
        assertTrue(PolymerCentrifugeLogic.canAcceptOutputFluid("latexcraft:white_liquid_latex", 7500, 8000, "latexcraft:white_liquid_latex", 500));
        assertFalse(PolymerCentrifugeLogic.canAcceptOutputFluid("latexcraft:white_liquid_latex", 7600, 8000, "latexcraft:white_liquid_latex", 500));
        assertFalse(PolymerCentrifugeLogic.canAcceptOutputFluid("latexcraft:liquid_goo", 500, 8000, "latexcraft:white_liquid_latex", 500));

        // Built-in fallbacks: raw iron doubling + fluid separation
        Optional<PolymerCentrifugeLogic.BuiltinRecipeSpec> iron = PolymerCentrifugeLogic.resolveBuiltinFallback(
                "minecraft:raw_iron", 1, "", RefineryIds.FLUID_KIND_EMPTY, 0, false);
        assertTrue(iron.isPresent());
        assertEquals(2, iron.get().primaryCount());
        assertTrue(iron.get().hasByproduct());

        Optional<PolymerCentrifugeLogic.BuiltinRecipeSpec> latexSep = PolymerCentrifugeLogic.resolveBuiltinFallback(
                null, 0, "latexcraft:liquid_latex", RefineryIds.FLUID_KIND_LIQUID_LATEX, 1000, true);
        assertTrue(latexSep.isPresent());
        assertEquals("latexcraft:white_liquid_latex", latexSep.get().outputFluidId());
        assertEquals(500, latexSep.get().outputFluidMb());

        Optional<PolymerCentrifugeLogic.BuiltinRecipeSpec> gooSep = PolymerCentrifugeLogic.resolveBuiltinFallback(
                null, 0, "latexcraft:liquid_goo", RefineryIds.FLUID_KIND_LIQUID_GOO, 1000, false);
        assertTrue(gooSep.isPresent());
        assertEquals("latexcraft:black_liquid_latex", gooSep.get().outputFluidId());
    }

    // -------------------------------------------------------------------------
    // 2. Pressurized Curing Autoclave Physics, Molten Boost & Fallbacks
    // -------------------------------------------------------------------------

    @Test
    void autoclavePressurizationMoltenBoostVentingAndFormatting() {
        // Standard latex pressurizes at +16 kPa/t, molten black latex at +20 kPa/t (+25% boost)
        int stdNext = CuringAutoclaveLogic.stepPressureKpa(0, 800, true, RefineryIds.FLUID_KIND_LIQUID_LATEX);
        int moltenNext = CuringAutoclaveLogic.stepPressureKpa(0, 800, true, RefineryIds.FLUID_KIND_MOLTEN_LATEX);
        assertEquals(CuringAutoclaveLogic.PRESSURIZE_RATE_KPA_PER_TICK, stdNext);
        assertEquals(CuringAutoclaveLogic.MOLTEN_PRESSURIZE_RATE_KPA_PER_TICK, moltenNext);
        assertTrue(moltenNext > stdNext);

        // Overshoot settles gently toward target, idle vents smoothly to 0
        assertEquals(594, CuringAutoclaveLogic.stepPressureKpa(600, 500, true, RefineryIds.FLUID_KIND_LIQUID_LATEX));
        assertEquals(494, CuringAutoclaveLogic.stepPressureKpa(500, 0, false, RefineryIds.FLUID_KIND_LIQUID_LATEX));
        assertEquals(0, CuringAutoclaveLogic.stepPressureKpa(3, 0, false, RefineryIds.FLUID_KIND_EMPTY));

        assertTrue(CuringAutoclaveLogic.isPressurizedFor(750, 700));
        assertFalse(CuringAutoclaveLogic.isPressurizedFor(699, 700));

        assertEquals("0.0 bar", CuringAutoclaveLogic.formatPressureBar(0));
        assertEquals("7.5 bar", CuringAutoclaveLogic.formatPressureBar(750));
        assertEquals("10.0 bar", CuringAutoclaveLogic.formatPressureBar(1000));

        float needleMin = CuringAutoclaveLogic.pressureDialNeedleRadians(0);
        float needleMax = CuringAutoclaveLogic.pressureDialNeedleRadians(1000);
        assertTrue(needleMin < 0.0F && needleMax > 0.0F && Float.isFinite(needleMin) && Float.isFinite(needleMax));

        // Built-in armor upgrade fallback preserves components
        Optional<CuringAutoclaveLogic.BuiltinRecipeSpec> gasMaskUpgrade =
                CuringAutoclaveLogic.resolveBuiltinFallback(
                        "latexcraft:gas_mask",
                        "latexcraft:rubber_steel_ingot",
                        "latexcraft:liquid_latex",
                        RefineryIds.FLUID_KIND_LIQUID_LATEX,
                        750,
                        true
                );
        assertTrue(gasMaskUpgrade.isPresent());
        assertEquals("latexcraft:tactical_gas_mask", gasMaskUpgrade.get().outputId());
        assertTrue(gasMaskUpgrade.get().preserveComponents());
    }

    // -------------------------------------------------------------------------
    // 3. Fluid Classification & 15-Bit Split ContainerData Energy Packing
    // -------------------------------------------------------------------------

    @Test
    void fluidClassificationMatchingAnd15BitEnergyPackingAreExact() {
        assertEquals(RefineryIds.FLUID_KIND_MOLTEN_LATEX, RefineryIds.classifyFluidId("latexcraft:molten_latex", false));
        assertEquals(RefineryIds.FLUID_KIND_MOLTEN_LATEX, RefineryIds.classifyFluidId("latexcraft:molten_latex_flowing", false));
        assertEquals(RefineryIds.FLUID_KIND_LIQUID_GOO, RefineryIds.classifyFluidId("latexcraft:liquid_goo", false));
        assertEquals(RefineryIds.FLUID_KIND_BLACK_LATEX, RefineryIds.classifyFluidId("latexcraft:black_liquid_latex", false));
        assertEquals(RefineryIds.FLUID_KIND_WHITE_LATEX, RefineryIds.classifyFluidId("latexcraft:white_liquid_latex", false));
        assertEquals(RefineryIds.FLUID_KIND_LIQUID_LATEX, RefineryIds.classifyFluidId("latexcraft:liquid_latex", true));
        assertEquals(RefineryIds.FLUID_KIND_WATER, RefineryIds.classifyFluidId("minecraft:water", false));
        assertEquals(RefineryIds.FLUID_KIND_EMPTY, RefineryIds.classifyFluidId("minecraft:lava", false));

        assertTrue(RefineryIds.matchesFluidSpec("molten_latex", "latexcraft:molten_latex", RefineryIds.FLUID_KIND_MOLTEN_LATEX, false));
        assertFalse(RefineryIds.matchesFluidSpec("molten_latex", "latexcraft:liquid_latex", RefineryIds.FLUID_KIND_LIQUID_LATEX, true));
        assertTrue(RefineryIds.matchesFluidSpec("any_latex", "latexcraft:black_liquid_latex", RefineryIds.FLUID_KIND_BLACK_LATEX, true));
        assertTrue(RefineryIds.matchesFluidSpec("any_goo", "latexcraft:liquid_goo", RefineryIds.FLUID_KIND_LIQUID_GOO, false));

        // Exact 15-bit split FE packing fits strictly inside signed 16-bit short [0..32767]
        for (int fe : new int[]{0, 1, 200, 32_767, 32_768, 40_000, 60_000, 1_000_000}) {
            int lo = RefineryIds.packEnergyLow(fe);
            int hi = RefineryIds.packEnergyHigh(fe);
            assertTrue(lo >= 0 && lo <= Short.MAX_VALUE, "Low half out of short range: " + lo);
            assertTrue(hi >= 0 && hi <= Short.MAX_VALUE, "High half out of short range: " + hi);
            assertEquals(fe, RefineryIds.unpackEnergy(lo, hi), "Energy roundtrip mismatch for " + fe);
        }
    }

    // -------------------------------------------------------------------------
    // 4. Data-Driven Recipes Audit (30+ Centrifuging + 18+ Autoclaving + 2 Craft)
    // -------------------------------------------------------------------------

    @Test
    void allCentrifugeAndAutoclaveRecipesValidAndCoverAll12MineralsAnd8DimOres() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        List<Path> centrifugeFiles;
        List<Path> autoclaveFiles;
        try (Stream<Path> walk = Files.list(recipeDir)) {
            List<Path> all = walk.filter(Files::isRegularFile).toList();
            centrifugeFiles = all.stream()
                    .filter(p -> p.getFileName().toString().startsWith("polymer_centrifuge_")
                            && !p.getFileName().toString().endsWith("_craft.json"))
                    .sorted().toList();
            autoclaveFiles = all.stream()
                    .filter(p -> p.getFileName().toString().startsWith("curing_autoclave_")
                            && !p.getFileName().toString().endsWith("_craft.json"))
                    .sorted().toList();
        }

        assertTrue(centrifugeFiles.size() >= 25,
                "Expected >= 25 centrifuging recipes covering all 12 minerals + 8 dim ores + fluids, got " + centrifugeFiles.size());
        assertTrue(autoclaveFiles.size() >= 15,
                "Expected >= 15 autoclaving recipes, got " + autoclaveFiles.size());

        // Verify crafting recipes for both machines exist
        assertTrue(Files.isRegularFile(recipeDir.resolve("polymer_centrifuge_craft.json")));
        assertTrue(Files.isRegularFile(recipeDir.resolve("curing_autoclave_craft.json")));

        StringBuilder allCentrifugeText = new StringBuilder();
        int dualFluidCentrifugeCount = 0;
        for (Path p : centrifugeFiles) {
            JsonObject obj = parseJsonNoBom(p);
            assertEquals("latexcraft:centrifuging", obj.get("type").getAsString(), p.getFileName().toString());
            assertTrue(obj.has("primary_output"), "Missing primary_output in " + p.getFileName());
            JsonObject prim = obj.getAsJsonObject("primary_output");
            assertTrue(prim.get("count").getAsInt() >= 1);
            assertTrue(obj.get("process_time").getAsInt() > 0);
            if (obj.has("output_fluid_amount") && obj.get("output_fluid_amount").getAsInt() > 0) {
                dualFluidCentrifugeCount++;
            }
            allCentrifugeText.append(obj).append('\n');
        }
        assertTrue(dualFluidCentrifugeCount >= 4, "Expected >= 4 dual-fluid separation recipes, got " + dualFluidCentrifugeCount);

        // Verify ALL 12 new V3 minerals + ALL 8 vanilla dim ores appear across centrifuging recipes
        String combined = allCentrifugeText.toString();
        for (String mineralToken : List.of(
                "vulcanite", "carbon_black", "elastium", "chrome_ferrite",
                "cinnabar", "phosphor", "abyssal_latexite", "obsidian_quartz",
                "silicone_beryl", "ferro_polymer", "prismatic_amber", "aether_elastomer"
        )) {
            assertTrue(combined.contains(mineralToken), "Centrifuge recipes missing V3 mineral: " + mineralToken);
        }
        for (String vanOre : List.of(
                "vulcanized_coal_ore", "vulcanized_iron_ore", "vulcanized_copper_ore", "vulcanized_gold_ore",
                "vulcanized_redstone_ore", "vulcanized_lapis_ore", "vulcanized_diamond_ore", "vulcanized_emerald_ore"
        )) {
            assertTrue(combined.contains(vanOre), "Centrifuge recipes missing vanilla dim ore: " + vanOre);
        }

        int moltenAutoclaveCount = 0;
        int preserveUpgradeCount = 0;
        for (Path p : autoclaveFiles) {
            JsonObject obj = parseJsonNoBom(p);
            assertEquals("latexcraft:autoclaving", obj.get("type").getAsString(), p.getFileName().toString());
            assertTrue(obj.has("primary"), "Missing primary in " + p.getFileName());
            assertTrue(obj.has("result"), "Missing result in " + p.getFileName());
            int reqP = obj.get("required_pressure").getAsInt();
            assertTrue(reqP >= 100 && reqP <= CuringAutoclaveLogic.MAX_PRESSURE_KPA,
                    "Invalid pressure in " + p.getFileName() + ": " + reqP);
            if ("molten_latex".equals(obj.get("fluid_type").getAsString())) {
                moltenAutoclaveCount++;
            }
            if (obj.has("preserve_components") && obj.get("preserve_components").getAsBoolean()) {
                preserveUpgradeCount++;
            }
        }
        assertTrue(moltenAutoclaveCount >= 6, "Expected >= 6 molten-latex autoclave recipes");
        assertTrue(preserveUpgradeCount >= 5, "Expected >= 5 enchantment-preserving armor/weapon autoclave upgrades");
    }

    // -------------------------------------------------------------------------
    // 5. 3D Models, Blockstates, Loot Tables, LabPBR Textures, GUIs & Fragment
    // -------------------------------------------------------------------------

    @Test
    void modelsBlockstatesLootTablesTexturesGuisAndFragmentAreZeroDefect() throws IOException {
        for (String machine : List.of("polymer_centrifuge", "curing_autoclave")) {
            // Blockstate has 8 facing x active variants
            JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/" + machine + ".json"));
            assertEquals(8, bs.getAsJsonObject("variants").size(), "Expected 8 blockstate variants for " + machine);

            // Non-primitive 3D block models (idle + active) with valid texture refs
            for (String suffix : List.of("", "_active")) {
                JsonObject model = parseJsonNoBom(assetsRoot.resolve("models/block/" + machine + suffix + ".json"));
                JsonArray elements = model.getAsJsonArray("elements");
                assertNotNull(elements, "Missing 3D elements in " + machine + suffix);
                assertTrue(elements.size() >= 18, "Expected detailed non-primitive 3D model (>=18 elements) for " + machine + suffix);
                for (Map.Entry<String, JsonElement> te : model.getAsJsonObject("textures").entrySet()) {
                    String ref = te.getValue().getAsString();
                    if (ref.startsWith("latexcraft:")) {
                        Path texPath = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                        assertTrue(Files.isRegularFile(texPath), "Missing referenced texture: " + ref);
                    }
                }
            }

            // Item definition & item model
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + machine + ".json")));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + machine + ".json")));

            // MC 26.4 strict loot table (singular condition + random_sequence)
            Path ltPath = dataRoot.resolve("loot_table/blocks/" + machine + ".json");
            String rawLt = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(rawLt.contains("\"conditions\"") || rawLt.contains("\"functions\""), "Legacy plural loot key in " + machine);
            JsonObject lt = parseJsonNoBom(ltPath);
            assertEquals("latexcraft:blocks/" + machine, lt.get("random_sequence").getAsString());

            // 256x256 custom GUI PNG with zero transparent RGB leaks
            Path guiPath = assetsRoot.resolve("textures/gui/" + machine + "_gui.png");
            BufferedImage gui = ImageIO.read(guiPath.toFile());
            assertNotNull(gui, "Missing GUI texture: " + guiPath);
            assertEquals(256, gui.getWidth());
            assertEquals(256, gui.getHeight());
            assertZeroTransparentRgbLeaks(gui, guiPath.getFileName().toString());
        }

        // BER entity textures
        for (String ent : List.of("polymer_centrifuge_rotor.png", "curing_autoclave_core.png")) {
            Path p = assetsRoot.resolve("textures/entity/" + ent);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img, "Missing BER texture: " + ent);
            assertZeroTransparentRgbLeaks(img, ent);
        }

        // Fragment validation: UTF-8 no-BOM, 100% lang_en <-> lang_it parity & placeholder parity
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc1_mach_cnt_aut.json");
        JsonObject frag = parseJsonNoBom(fragPath);
        assertEquals("lc1-mach-cnt-aut", frag.get("worker").getAsString());
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "lang_en and lang_it key mismatch in fragment");
        assertTrue(en.size() >= 35, "Expected rich localization keys in fragment");

        for (String key : en.keySet()) {
            List<String> phEn = extractPlaceholders(en.get(key).getAsString());
            List<String> phIt = extractPlaceholders(it.get(key).getAsString());
            assertEquals(phEn, phIt, "Placeholder mismatch on key " + key);
        }
    }

    // -------------------------------------------------------------------------
    // 6. Dedicated-Server Side-Safety Static Guard for Exclusive Package
    // -------------------------------------------------------------------------

    @Test
    void commonRefineryClassesContainZeroClientOrJeiReferences() throws IOException {
        List<Path> commonFiles;
        try (Stream<Path> walk = Files.walk(javaRefineryRoot)) {
            commonFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .filter(p -> !javaRefineryRoot.relativize(p).toString().replace('\\', '/').startsWith("client/"))
                    .sorted()
                    .toList();
        }
        assertTrue(commonFiles.size() >= 14, "Expected full common refinery Java set, found " + commonFiles.size());

        List<String> leaks = new ArrayList<>();
        for (Path file : commonFiles) {
            String src = Files.readString(file, StandardCharsets.UTF_8);
            String name = file.getFileName().toString();
            for (String line : src.split("\\R")) {
                String trimmed = line.trim();
                if (trimmed.startsWith("import ")) {
                    if (trimmed.contains("net.minecraft.client.")
                            || trimmed.contains("com.mojang.blaze3d.")
                            || trimmed.contains("mezz.jei.")
                            || trimmed.contains(".client.")) {
                        leaks.add(name + ": " + trimmed);
                    }
                }
            }
        }
        assertEquals(List.of(), leaks, "Forbidden client/JEI imports in common refinery classes");
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static void assertZeroTransparentRgbLeaks(BufferedImage img, String label) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        int leaks = 0;
        for (int argb : px) {
            if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                leaks++;
            }
        }
        assertEquals(0, leaks, "Transparent RGB leaks in " + label);
    }

    private static List<String> extractPlaceholders(String text) {
        List<String> out = new ArrayList<>();
        Matcher m = FORMAT_PLACEHOLDER.matcher(text);
        while (m.find()) {
            out.add(m.group());
        }
        return out;
    }
}
