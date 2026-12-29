package com.latexcraft.compat;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.client.fbx.FbxRetargeter;
import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.FbxWearableSlot;
import com.latexcraft.compat.CompatBytecodeInspector.ClassAudit;
import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.compat.ifcompat.IndustrialForegoingCompat;
import com.latexcraft.compat.jei.LatexJeiRecipeSync;
import com.latexcraft.compat.jei.LatexTapJeiRecipe;
import com.latexcraft.machine.VulcanizerLogic;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;

/**
 * Full 6-configuration optional-mod compatibility isolation matrix test:
 * <ol>
 *   <li>Standalone (0 optional mods)</li>
 *   <li>+Industrial Foregoing ({@code industrialforegoing})</li>
 *   <li>+Curios ({@code curios})</li>
 *   <li>+fbxskins ({@code fbxskins})</li>
 *   <li>+JEI ({@code jei})</li>
 *   <li>ALL-4-together ({@code industrialforegoing} + {@code curios} + {@code fbxskins} + {@code jei})</li>
 * </ol>
 *
 * <p>Validates bytecode reachability isolation, conditional recipe evaluation, {@code neoforge.mods.toml}
 * dependency satisfaction, and real standalone JVM execution with zero optional mod JARs on the
 * test runtime classpath.
 */
class CompatIsolationMatrixTest {

    record MatrixScenario(
            String name,
            boolean ifLoaded,
            boolean curiosLoaded,
            boolean fbxLoaded,
            boolean jeiLoaded
    ) {
        Set<String> activeModIds() {
            Set<String> mods = new HashSet<>(Set.of("neoforge", "minecraft", ModIds.MOD_ID));
            if (ifLoaded) {
                mods.add(ModIds.MOD_INDUSTRIAL_FOREGOING);
            }
            if (curiosLoaded) {
                mods.add(ModIds.MOD_CURIOS);
            }
            if (fbxLoaded) {
                mods.add(ModIds.MOD_FBXSKINS);
            }
            if (jeiLoaded) {
                mods.add(ModIds.MOD_JEI);
            }
            return mods;
        }
    }

    private static Path projectRoot;
    private static List<ClassAudit> allClasses;
    private static List<Map<String, String>> modsTomlDeps;
    private static List<JsonObject> allRecipes;

    @BeforeAll
    static void loadFixtures() throws IOException {
        projectRoot = CompatBytecodeInspector.locateProjectRoot();
        allClasses = CompatBytecodeInspector.scanAllMainClasses();
        modsTomlDeps = CompatManifestAndDataTest.parseDependencyTables(
                projectRoot.resolve("src/main/resources/META-INF/neoforge.mods.toml"));

        Path recipeDir = projectRoot.resolve("src/main/resources/data/latexcraft/recipe");
        try (Stream<Path> walk = Files.walk(recipeDir)) {
            allRecipes = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .map(p -> {
                        try {
                            return JsonParser.parseString(Files.readString(p, StandardCharsets.UTF_8))
                                    .getAsJsonObject();
                        } catch (IOException e) {
                            throw new RuntimeException(e);
                        }
                    })
                    .toList();
        }
    }

    static Stream<MatrixScenario> sixMatrixScenarios() {
        return Stream.of(
                new MatrixScenario("Standalone (0 optional mods)", false, false, false, false),
                new MatrixScenario("+Industrial Foregoing", true, false, false, false),
                new MatrixScenario("+Curios", false, true, false, false),
                new MatrixScenario("+fbxskins", false, false, true, false),
                new MatrixScenario("+JEI", false, false, false, true),
                new MatrixScenario("ALL-4-together (+IF +Curios +fbxskins +JEI)", true, true, true, true)
        );
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("sixMatrixScenarios")
    void bytecodeReachabilityNeverTouchesAbsentOptionalMods(MatrixScenario scenario) {
        Set<String> reachable = CompatBytecodeInspector.computeReachableClasses(
                allClasses,
                scenario.ifLoaded(),
                scenario.curiosLoaded(),
                scenario.fbxLoaded(),
                scenario.jeiLoaded()
        );
        Map<String, List<String>> hits =
                CompatBytecodeInspector.findReferencedOptionalPrefixes(allClasses, reachable);

        // Industrial Foregoing & Titanium must NEVER appear in bytecode even when IF is active
        assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_IF_MAIN),
                scenario.name() + ": unexpected com.buuz135.industrial.* bytecode ref");
        assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_IF_LEGACY),
                scenario.name() + ": unexpected com.buuz135.industrialforegoing.* bytecode ref");
        assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_TITANIUM),
                scenario.name() + ": unexpected com.hrznstudio.titanium.* bytecode ref");

        // fbxskins reachable iff fbxLoaded
        if (scenario.fbxLoaded()) {
            assertFalse(hits.get(CompatBytecodeInspector.PREFIX_FBXSKINS).isEmpty(),
                    scenario.name() + ": expected FbxSkinsRuntime reachable when fbxskins is loaded");
        } else {
            assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_FBXSKINS),
                    scenario.name() + ": dev.fbxskins.* leaked into reachable classes without fbxskins!");
        }

        // curios reachable iff curiosLoaded
        if (scenario.curiosLoaded()) {
            assertFalse(hits.get(CompatBytecodeInspector.PREFIX_CURIOS_VENDOR).isEmpty(),
                    scenario.name() + ": expected Curios bridges reachable when curios is loaded");
        } else {
            assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_CURIOS_VENDOR),
                    scenario.name() + ": top.theillusivec4.* leaked into reachable classes without curios!");
        }

        // jei reachable iff jeiLoaded
        if (scenario.jeiLoaded()) {
            assertFalse(hits.get(CompatBytecodeInspector.PREFIX_JEI).isEmpty(),
                    scenario.name() + ": expected @JeiPlugin cluster reachable when jei is loaded");
        } else {
            assertEquals(List.of(), hits.get(CompatBytecodeInspector.PREFIX_JEI),
                    scenario.name() + ": mezz.jei.* leaked into reachable classes without jei!");
        }
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("sixMatrixScenarios")
    void modsTomlAndConditionalRecipesEvaluateCleanlyInScenario(MatrixScenario scenario) {
        Set<String> activeMods = scenario.activeModIds();

        // 1. Every required dependency in neoforge.mods.toml must be satisfied in this scenario
        for (Map<String, String> dep : modsTomlDeps) {
            if ("required".equals(dep.get("type"))) {
                assertTrue(activeMods.contains(dep.get("modId")),
                        scenario.name() + ": required dependency '" + dep.get("modId") + "' is unmet!");
            }
        }

        // 2. Evaluate all neoforge:conditions and confirm active recipes reference ZERO absent mod namespaces
        int activeStandalone = 0;
        int activeConditionalIf = 0;
        for (JsonObject recipe : allRecipes) {
            boolean enabled = evaluateNeoForgeConditions(recipe, activeMods);
            if (!enabled) {
                continue;
            }
            if (recipe.has("neoforge:conditions")) {
                activeConditionalIf++;
            } else {
                activeStandalone++;
            }

            Set<String> ids = new HashSet<>();
            CompatManifestAndDataTest.collectResourceIds(recipe, ids);
            for (String id : ids) {
                String ns = id.substring(0, id.indexOf(':'));
                if (CompatManifestAndDataTest.OPTIONAL_NAMESPACES.contains(ns)) {
                    assertTrue(activeMods.contains(ns),
                            scenario.name() + ": active recipe references absent optional mod '" + id + "'!");
                }
            }
        }

        assertTrue(activeStandalone >= 55,
                scenario.name() + ": expected >= 55 active standalone recipes, got " + activeStandalone);
        if (scenario.ifLoaded()) {
            assertTrue(activeConditionalIf >= 6,
                    scenario.name() + ": expected >= 6 active IF recipes when IF loaded, got " + activeConditionalIf);
        } else {
            assertEquals(0, activeConditionalIf,
                    scenario.name() + ": expected 0 active IF recipes when IF absent, got " + activeConditionalIf);
        }

        // 3. Pure-Java compat logic matrix matches scenario flags
        assertEquals(scenario.ifLoaded(),
                IndustrialForegoingCompat.isEnabled(scenario.ifLoaded(), true));
        assertTrue(IndustrialForegoingCompat.isAcceptedLatexFluidId(
                IndustrialForegoingCompat.OWN_LATEX_FLUID_NAME, scenario.ifLoaded()));
        assertEquals(scenario.ifLoaded(),
                IndustrialForegoingCompat.isAcceptedLatexFluidId(
                        IndustrialForegoingCompat.IF_LATEX_FLUID_NAME, scenario.ifLoaded()));
        assertEquals(scenario.ifLoaded(),
                IndustrialForegoingCompat.isIfLatexBucketId(
                        IndustrialForegoingCompat.IF_LATEX_BUCKET_NAME, scenario.ifLoaded()));

        Optional<VulcanizerLogic.RecipeSpec> ifDryRubberRecipe = VulcanizerLogic.resolveBuiltinRecipe(
                IndustrialForegoingCompat.IF_DRY_RUBBER_NAME, null, 0, scenario.ifLoaded());
        assertEquals(scenario.ifLoaded(), ifDryRubberRecipe.isPresent(),
                scenario.name() + ": IF dryrubber Vulcanizer builtin recipe must match ifLoaded flag");

        Optional<VulcanizerLogic.RecipeSpec> standaloneSheetRecipe = VulcanizerLogic.resolveBuiltinRecipe(
                ModIds.full(ModIds.RAW_LATEX_BOTTLE), null, 0, scenario.ifLoaded());
        assertTrue(standaloneSheetRecipe.isPresent(),
                scenario.name() + ": standalone Vulcanizer recipe must ALWAYS resolve");
    }

    @Test
    void standaloneRuntimeClasspathHasZeroOptionalJarsAndAllFacadesDegradeGracefully() throws Exception {
        // Confirm this test JVM truly runs WITHOUT any of the 4 optional mod JARs on runtime classpath
        ClassLoader cl = CompatIsolationMatrixTest.class.getClassLoader();
        for (String absentClass : List.of(
                "dev.fbxskins.FbxSkins",
                "top.theillusivec4.curios.api.CuriosApi",
                "com.buuz135.industrial.module.ModuleCore",
                "mezz.jei.api.IModPlugin"
        )) {
            assertThrows(ClassNotFoundException.class,
                    () -> Class.forName(absentClass, false, cl),
                    "Optional mod class should NOT be on standalone test runtime classpath: " + absentClass);
        }

        // 1. Industrial Foregoing compat facade degrades cleanly
        assertFalse(IndustrialForegoingCompat.isModPresent());
        assertFalse(IndustrialForegoingCompat.isLoaded());
        assertEquals(250, IndustrialForegoingCompat.getFluidContributionMb(
                ModIds.full(ModIds.RAW_LATEX_BOTTLE), false));
        assertEquals(0, IndustrialForegoingCompat.getFluidContributionMb(
                IndustrialForegoingCompat.IF_LATEX_BUCKET_NAME, false));
        assertEquals(1000, IndustrialForegoingCompat.getFluidContributionMb(
                IndustrialForegoingCompat.IF_LATEX_BUCKET_NAME, true));

        // 2. Curios compat facade degrades cleanly without Curios-Suite jar
        assertFalse(CuriosCompat.isCuriosLoaded());
        assertDoesNotThrow(() -> CuriosCompat.registerCurios(null));
        assertTrue(CuriosCompat.findEquippedWearables(null).isEmpty());
        assertTrue(CuriosCompat.findCurioStacks(null, CuriosCompat.SLOT_BODY).isEmpty());
        assertTrue(CuriosCompat.findFirstCurioInSlot(null, CuriosCompat.SLOT_HEAD, s -> true).isEmpty());
        assertFalse(CuriosCompat.hasCurioInSlot(null, CuriosCompat.SLOT_FEET, s -> true));

        // 3. Collar Curios bridge degrades cleanly without Curios-Suite jar
        Class<?> collarBridge = Class.forName("com.latexcraft.leash.CollarCuriosBridge", true, cl);
        Method isCuriosAvailable = collarBridge.getDeclaredMethod("isCuriosAvailable");
        isCuriosAvailable.setAccessible(true);
        assertEquals(Boolean.FALSE, isCuriosAvailable.invoke(null));

        // 4. fbxskins bridge & retargeter degrade cleanly without fbxskins jar
        assertFalse(FbxSkinsBridge.isAvailable());
        assertFalse(FbxSkinsBridge.hasActiveFbxSkin(null));
        assertNull(FbxSkinsBridge.extractPlayerPose(null, null));
        assertNull(FbxSkinsBridge.bakeWearable(FbxWearableSlot.GAS_MASK, new byte[0], null, null, null));
        assertFalse(FbxSkinsBridge.isIrisShaderPackInUse());
        assertFalse(FbxSkinsBridge.isIrisShadowPass());
        assertFalse(FbxRetargeter.retarget(null, null, null, new float[12]),
                "Null target FBX avatar must cleanly return false for vanilla fallback rendering");

        // 5. JEI common sync & pure tap recipe helpers load cleanly without JEI jar
        assertDoesNotThrow(() -> Class.forName(LatexJeiRecipeSync.class.getName(), true, cl));
        assertEquals(1200, LatexTapJeiRecipe.computeBottleFillTicks(240, 50));
        assertEquals("12.0", LatexTapJeiRecipe.formatSeconds(240));
    }

    private static boolean evaluateNeoForgeConditions(JsonObject recipe, Set<String> activeMods) {
        if (!recipe.has("neoforge:conditions")) {
            return true;
        }
        JsonArray conditions = recipe.getAsJsonArray("neoforge:conditions");
        for (JsonElement elem : conditions) {
            JsonObject cond = elem.getAsJsonObject();
            String type = cond.get("type").getAsString();
            if ("neoforge:mod_loaded".equals(type)) {
                String modId = cond.get("modid").getAsString();
                if (!activeMods.contains(modId)) {
                    return false;
                }
            }
        }
        return true;
    }
}
