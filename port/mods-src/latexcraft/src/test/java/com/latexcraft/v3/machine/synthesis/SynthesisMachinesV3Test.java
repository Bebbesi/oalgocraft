package com.latexcraft.v3.machine.synthesis;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 test suite for the Wave 1 V3 Synthesis Machines module:
 * <ol>
 *   <li>Bioluminescent Resin Synthesizer ({@code bio_resin_synthesizer})</li>
 *   <li>Latex-Steel Infusion Chamber ({@code latex_steel_infuser})</li>
 *   <li>Vacuum Latex Condenser ({@code vacuum_latex_condenser})</li>
 * </ol>
 *
 * <p>Covers registry ID hygiene, lossless 32-bit ContainerData sync, all built-in recipes, pressure
 * mechanics, environment mist/tree/liquid harvesting, Industrial Foregoing compat, sound anti-spam
 * cooldown, dedicated-server side-safety, and complete disk verification of models, textures,
 * LabPBR maps, GUIs, loot tables, recipes, and the V3 fragment.
 */
class SynthesisMachinesV3Test {

    private static final Path MOD_ROOT = findProjectRoot();
    private static final Path ASSETS = MOD_ROOT.resolve("src/main/resources/assets/latexcraft");
    private static final Path DATA = MOD_ROOT.resolve("src/main/resources/data/latexcraft");
    private static final Path JAVA_SYNTH =
            MOD_ROOT.resolve("src/main/java/com/latexcraft/v3/machine/synthesis");

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve(Path.of("src", "main", "java")))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException(
                "Could not locate LatexCraft project root from working dir: " + Path.of("").toAbsolutePath());
    }

    @Test
    void idsAreValidUniqueAndCollisionFreeWithV1AndV2() {
        assertEquals(3, SynthesisIdsV3.MACHINE_BLOCK_IDS.size());
        assertEquals(10, SynthesisIdsV3.SPECIALTY_ITEM_IDS.size());
        assertEquals(2, SynthesisIdsV3.RECIPE_TYPE_IDS.size());

        Set<String> existing = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        existing.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        Set<String> seen = new HashSet<>();
        for (String id : SynthesisIdsV3.ALL_ITEM_AND_BLOCK_IDS) {
            assertTrue(SynthesisIdsV3.isValidPath(id), "Invalid path: " + id);
            assertTrue(seen.add(id), "Duplicate synthesis ID: " + id);
            assertFalse(existing.contains(id), "Collides with v1/v2 ID: " + id);
        }
        for (String rId : SynthesisIdsV3.RECIPE_TYPE_IDS) {
            assertTrue(SynthesisIdsV3.isValidPath(rId), "Invalid recipe type: " + rId);
        }
    }

    @Test
    void lossless32BitContainerDataRoundtripAndClamping() {
        int[] samples = {0, 1, 255, 32_767, 32_768, 40_000, 65_535, 65_536, 80_000, 250_000, Integer.MAX_VALUE};
        for (int value : samples) {
            int lo = SynthesisMath.packLow16(value);
            int hi = SynthesisMath.packHigh16(value);
            assertTrue(lo >= Short.MIN_VALUE && lo <= Short.MAX_VALUE);
            assertTrue(hi >= Short.MIN_VALUE && hi <= Short.MAX_VALUE);
            assertEquals(value, SynthesisMath.unpackInt32(lo, hi), "Mismatch for " + value);
        }
        assertEquals(0, SynthesisMath.unpackInt32(SynthesisMath.packLow16(-42), SynthesisMath.packHigh16(-42)));

        assertEquals(0, SynthesisMath.clampFluid(-50, 8000));
        assertEquals(8000, SynthesisMath.clampFluid(99999, 8000));
        assertEquals(0, SynthesisMath.clampEnergy(-10, 40000));
        assertEquals(40000, SynthesisMath.clampEnergy(999999, 40000));
        assertEquals(1000, SynthesisMath.clampPressure(5000, 1000));
        assertEquals(0, SynthesisMath.clampPressure(-5, 1000));
        assertEquals(0.0F, SynthesisMath.sanitizeExperience(Float.NaN), 1e-6F);
        assertEquals(0.0F, SynthesisMath.sanitizeChance(Float.POSITIVE_INFINITY), 1e-6F);
        assertEquals(1.0F, SynthesisMath.sanitizeChance(2.5F), 1e-6F);
        assertEquals("9.0", SynthesisMath.formatTicksAsSeconds(180));
        assertEquals("0.0", SynthesisMath.formatTicksAsSeconds(0));

        // Ambient sound anti-spam cooldown invariant
        assertTrue(SynthesisMath.canPlayAmbientSound(10_000L, 0L, 3_600L));
        assertFalse(SynthesisMath.canPlayAmbientSound(12_000L, 10_000L, 3_600L));
        assertTrue(SynthesisMath.canPlayAmbientSound(13_600L, 10_000L, 3_600L));
    }

    @Test
    void bioSynthesizerRecipesFuelsAndByproductRolls() {
        List<BioSynthesizerLogic.RecipeSpec> recipes = BioSynthesizerLogic.getBuiltinRecipes();
        assertTrue(recipes.size() >= 14, "Expected 14+ bio synthesis recipes, found " + recipes.size());
        assertEquals(20, recipes.size());

        // Glowing kelp + glow ink sac + 250 mB -> bio_synthesizer_gel x2
        Optional<BioSynthesizerLogic.RecipeSpec> kelpGel = BioSynthesizerLogic.resolveBuiltinRecipe(
                ModIdsV2.full(ModIdsV2.ABYSSAL_KELP_FROND), "minecraft:glow_ink_sac", 250);
        assertTrue(kelpGel.isPresent());
        assertEquals(SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_GEL), kelpGel.get().outputId());
        assertEquals(2, kelpGel.get().outputCount());

        // Insufficient fluid rejected
        assertTrue(BioSynthesizerLogic.resolveBuiltinRecipe(
                ModIdsV2.full(ModIdsV2.ABYSSAL_KELP_FROND), "minecraft:glow_ink_sac", 249).isEmpty());

        // Mineral-integrated recipes (phosphor_crystal + prismatic_amber_gem -> neon_core)
        Optional<BioSynthesizerLogic.RecipeSpec> neonCore = BioSynthesizerLogic.resolveBuiltinRecipe(
                "latexcraft:phosphor_crystal", "latexcraft:prismatic_amber_gem", 750);
        assertTrue(neonCore.isPresent());
        assertEquals(SynthesisIdsV3.full(SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE), neonCore.get().outputId());
        assertEquals(2, neonCore.get().outputCount());

        // Bio catalyst fuel durations
        assertTrue(BioSynthesizerLogic.getBioFuelDuration("latexcraft:phosphor_crystal") > 0);
        assertTrue(BioSynthesizerLogic.getBioFuelDuration("minecraft:glowstone_dust") > 0);
        assertEquals(0, BioSynthesizerLogic.getBioFuelDuration("minecraft:cobblestone"));

        // Byproduct roll boundaries
        assertFalse(BioSynthesizerLogic.rollByproduct(0.0F, 0.0F));
        assertTrue(BioSynthesizerLogic.rollByproduct(1.0F, 0.999F));
        assertTrue(BioSynthesizerLogic.rollByproduct(0.25F, 0.24F));
        assertFalse(BioSynthesizerLogic.rollByproduct(0.25F, 0.25F));
        assertFalse(BioSynthesizerLogic.rollByproduct(0.25F, Float.NaN));
    }

    @Test
    void infusionChamberRecipesPressureAndSpeedScaling() {
        List<InfusionChamberLogic.RecipeSpec> recipes = InfusionChamberLogic.getBuiltinRecipes();
        assertTrue(recipes.size() >= 14, "Expected 14+ latex infusion recipes, found " + recipes.size());
        assertEquals(20, recipes.size());

        // Weapon blank starter infusion (0 kPa min)
        Optional<InfusionChamberLogic.RecipeSpec> blank = InfusionChamberLogic.resolveBuiltinRecipe(
                ModIds.full(ModIds.RUBBER_STEEL_INGOT),
                ModIds.full(ModIds.VULCANIZED_RUBBER),
                ModIds.full(ModIds.STEEL_RING),
                500,
                0
        );
        assertTrue(blank.isPresent());
        assertEquals(SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK), blank.get().outputId());

        // Sovereign whip requires >= 600 kPa
        assertTrue(InfusionChamberLogic.resolveBuiltinRecipe(
                SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK),
                ModIdsV2.full(ModIdsV2.SOVEREIGN_ABYSSAL_CROWN),
                SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE),
                2000,
                599
        ).isEmpty());
        Optional<InfusionChamberLogic.RecipeSpec> whip = InfusionChamberLogic.resolveBuiltinRecipe(
                SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK),
                ModIdsV2.full(ModIdsV2.SOVEREIGN_ABYSSAL_CROWN),
                SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE),
                2000,
                600
        );
        assertTrue(whip.isPresent());
        assertEquals(ModIdsV2.full(ModIdsV2.SOVEREIGN_ABYSSAL_WHIP), whip.get().outputId());

        // Aether-Elastomer direct core forging
        Optional<InfusionChamberLogic.RecipeSpec> aetherCore = InfusionChamberLogic.resolveBuiltinRecipe(
                SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_RELIC_MATRIX),
                "latexcraft:aether_elastomer_ingot",
                "latexcraft:prismatic_amber_gem",
                1500,
                700
        );
        assertTrue(aetherCore.isPresent());
        assertEquals(SynthesisIdsV3.full(SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE), aetherCore.get().outputId());

        // Pressure ramp, decay, speed boost, and residue pearl rule
        assertEquals(4, InfusionChamberLogic.stepPressureKpa(0, true, 500));
        assertEquals(0, InfusionChamberLogic.stepPressureKpa(0, true, 0));
        assertEquals(498, InfusionChamberLogic.stepPressureKpa(500, false, 1000));
        assertEquals(1.0F, InfusionChamberLogic.computePressureSpeedMultiplier(400), 1e-5F);
        assertEquals(1.5F, InfusionChamberLogic.computePressureSpeedMultiplier(1000), 1e-5F);
        assertEquals(1, InfusionChamberLogic.computeProgressStep(600));
        assertEquals(2, InfusionChamberLogic.computeProgressStep(850));
        assertFalse(InfusionChamberLogic.yieldsResiduePearl(1000));
        assertTrue(InfusionChamberLogic.yieldsResiduePearl(1500));
    }

    @Test
    void vacuumCondenserEnvironmentHarvestingModesAndIfCompat() {
        // Passive in Overworld with no adjacent trees/pools -> 0 mB/s; FE overclock harvests trace 30 mB/s
        assertEquals(0, VacuumCondenserLogic.computeHarvestRateMbPerSec(false, 0, 0, 0, false, false));
        assertEquals(30, VacuumCondenserLogic.computeHarvestRateMbPerSec(false, 0, 0, 0, true, false));

        // Passive in Latex Dimension harvests 60 mB/s atmospheric mist; FE overclock = 180 mB/s
        assertEquals(60, VacuumCondenserLogic.computeHarvestRateMbPerSec(true, 0, 0, 0, false, false));
        assertEquals(180, VacuumCondenserLogic.computeHarvestRateMbPerSec(true, 0, 0, 0, true, false));

        // Adjacent Latex Trees + Liquid Latex Pools + Filter (+25%) + Overclock (3x)
        int passiveTreesAndPools = VacuumCondenserLogic.computeHarvestRateMbPerSec(true, 2, 0, 2, false, false);
        assertEquals(60 + 80 + 110, passiveTreesAndPools);
        int boosted = VacuumCondenserLogic.computeHarvestRateMbPerSec(true, 2, 0, 2, true, true);
        assertEquals((passiveTreesAndPools * 3 * 5) / 4, boosted);

        // Mode cycling & pearl condensation gating
        assertEquals(VacuumCondenserLogic.CondenserMode.FLUID_ONLY,
                VacuumCondenserLogic.CondenserMode.BALANCED.next());
        assertEquals(VacuumCondenserLogic.CondenserMode.PEARL_FOCUS,
                VacuumCondenserLogic.CondenserMode.FLUID_ONLY.next());
        assertEquals(VacuumCondenserLogic.CondenserMode.BALANCED,
                VacuumCondenserLogic.CondenserMode.PEARL_FOCUS.next());

        assertFalse(VacuumCondenserLogic.shouldCondensePearl(VacuumCondenserLogic.CondenserMode.FLUID_ONLY, 16_000));
        assertFalse(VacuumCondenserLogic.shouldCondensePearl(VacuumCondenserLogic.CondenserMode.BALANCED, 1_999));
        assertTrue(VacuumCondenserLogic.shouldCondensePearl(VacuumCondenserLogic.CondenserMode.BALANCED, 2_000));
        assertTrue(VacuumCondenserLogic.shouldCondensePearl(VacuumCondenserLogic.CondenserMode.PEARL_FOCUS, 500));
        assertFalse(VacuumCondenserLogic.shouldCondensePearl(VacuumCondenserLogic.CondenserMode.PEARL_FOCUS, 499));

        // Container auto-fill: Latex Dimension fills Mist Canister, Overworld fills Raw Latex Bottle, IF compat bucket
        var dimBottle = VacuumCondenserLogic.resolveContainerFill("minecraft:glass_bottle", 500, true, false);
        assertTrue(dimBottle.isPresent());
        assertEquals(SynthesisIdsV3.full(SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER), dimBottle.get().outputItemId());

        var owBottle = VacuumCondenserLogic.resolveContainerFill("minecraft:glass_bottle", 500, false, false);
        assertTrue(owBottle.isPresent());
        assertEquals(ModIds.full(ModIds.RAW_LATEX_BOTTLE), owBottle.get().outputItemId());

        var ifBucket = VacuumCondenserLogic.resolveContainerFill("minecraft:bucket", 1000, false, true);
        assertTrue(ifBucket.isPresent());
        assertEquals(IndustrialForegoingCompat.IF_LATEX_BUCKET_NAME, ifBucket.get().outputItemId());
    }

    @Test
    void dedicatedServerSideSafetyNoClientOrJeiImportsInCommonPackage() throws IOException {
        assertTrue(Files.isDirectory(JAVA_SYNTH), "Missing synthesis package: " + JAVA_SYNTH);
        try (Stream<Path> walk = Files.walk(JAVA_SYNTH)) {
            List<Path> commonFiles = walk
                    .filter(p -> p.toString().endsWith(".java"))
                    .filter(p -> !p.toString().replace('\\', '/').contains("/client/"))
                    .filter(p -> !p.toString().replace('\\', '/').contains("/jei/"))
                    .toList();
            assertFalse(commonFiles.isEmpty());
            for (Path file : commonFiles) {
                String src = Files.readString(file, StandardCharsets.UTF_8);
                String noComments = src.replaceAll("/\\*[\\s\\S]*?\\*/", "").replaceAll("//.*", "");
                assertFalse(noComments.contains("import net.minecraft.client."),
                        "Client import leaked into common class: " + file);
                assertFalse(noComments.contains("import com.mojang.blaze3d."),
                        "Blaze3D import leaked into common class: " + file);
                assertFalse(noComments.contains("import mezz.jei."),
                        "JEI import leaked into common class: " + file);
                assertFalse(noComments.contains(".client."),
                        "Client subpackage reference leaked into common class: " + file);
            }
        }
    }

    @Test
    void allModelsTexturesGuisLootTablesRecipesAndFragmentExistAndParseCleanly() throws IOException {
        // 3 machine blockstates, item defs, item models, loot tables
        for (String id : SynthesisIdsV3.MACHINE_BLOCK_IDS) {
            assertValidJson(ASSETS.resolve("blockstates/" + id + ".json"));
            assertValidJson(ASSETS.resolve("items/" + id + ".json"));
            assertValidJson(ASSETS.resolve("models/item/" + id + ".json"));
            assertValidJson(DATA.resolve("loot_table/blocks/" + id + ".json"));
        }

        // 6 detailed non-primitive 3D block models (>= 15 elements each!)
        for (String model : List.of(
                "bio_synthesizer_off", "bio_synthesizer_on",
                "infusion_chamber_off", "infusion_chamber_on",
                "vacuum_condenser_off", "vacuum_condenser_on"
        )) {
            JsonObject obj = assertValidJson(ASSETS.resolve("models/block/" + model + ".json"));
            assertTrue(obj.has("elements") && obj.getAsJsonArray("elements").size() >= 15,
                    "Model must be a rich multi-element 3D model: " + model);
        }

        // 18 block textures + LabPBR 1.3 _n and _s maps = 54 PNGs
        for (String tex : List.of(
                "bio_synthesizer_casing", "bio_synthesizer_front", "bio_synthesizer_front_on",
                "bio_synthesizer_glass", "bio_synthesizer_top", "bio_synthesizer_core_on",
                "infusion_chamber_casing", "infusion_chamber_front", "infusion_chamber_front_on",
                "infusion_chamber_coil", "infusion_chamber_coil_on", "infusion_chamber_top",
                "vacuum_condenser_casing", "vacuum_condenser_front", "vacuum_condenser_front_on",
                "vacuum_condenser_intake", "vacuum_condenser_top", "vacuum_condenser_glass"
        )) {
            assertTrue(Files.isRegularFile(ASSETS.resolve("textures/block/" + tex + ".png")), "Missing " + tex);
            assertTrue(Files.isRegularFile(ASSETS.resolve("textures/block/" + tex + "_n.png")), "Missing " + tex + "_n");
            assertTrue(Files.isRegularFile(ASSETS.resolve("textures/block/" + tex + "_s.png")), "Missing " + tex + "_s");
        }

        // 3 studio GUI atlases
        for (String gui : List.of("bio_synthesizer_gui", "infusion_chamber_gui", "vacuum_condenser_gui")) {
            assertTrue(Files.isRegularFile(ASSETS.resolve("textures/gui/" + gui + ".png")), "Missing GUI: " + gui);
        }

        // 10 specialty items: item def + model + texture
        for (String itemId : SynthesisIdsV3.SPECIALTY_ITEM_IDS) {
            assertValidJson(ASSETS.resolve("items/" + itemId + ".json"));
            assertValidJson(ASSETS.resolve("models/item/" + itemId + ".json"));
            assertTrue(Files.isRegularFile(ASSETS.resolve("textures/item/" + itemId + ".png")),
                    "Missing item texture: " + itemId);
        }

        // Count & validate recipes on disk (>= 14 bio_synthesis, >= 14 latex_infusion)
        Path recipeDir = DATA.resolve("recipe");
        int bioCount = 0;
        int infCount = 0;
        try (Stream<Path> files = Files.list(recipeDir)) {
            for (Path p : files.filter(f -> f.toString().endsWith(".json")).toList()) {
                String fn = p.getFileName().toString();
                if (fn.startsWith("bio_synthesizer_")
                        || fn.startsWith("infusion_chamber_")
                        || fn.startsWith("vacuum_condenser_")) {
                    JsonObject r = assertValidJson(p);
                    String type = r.get("type").getAsString();
                    if ("latexcraft:bio_synthesis".equals(type)) {
                        bioCount++;
                    } else if ("latexcraft:latex_infusion".equals(type)) {
                        infCount++;
                    }
                }
            }
        }
        assertTrue(bioCount >= 14, "Expected >=14 bio_synthesis JSON recipes, got " + bioCount);
        assertTrue(infCount >= 14, "Expected >=14 latex_infusion JSON recipes, got " + infCount);

        // V3 Fragment schema & EN/IT lang parity
        JsonObject frag = assertValidJson(MOD_ROOT.resolve("tools/v3_fragments/lc1_mach_cat_inf.json"));
        assertEquals("lc1-mach-cat-inf", frag.get("worker").getAsString());
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "lang_en and lang_it key sets must match 100%");
    }

    private static JsonObject assertValidJson(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM forbidden in: " + path);
        JsonElement el = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object in: " + path);
        return el.getAsJsonObject();
    }
}
