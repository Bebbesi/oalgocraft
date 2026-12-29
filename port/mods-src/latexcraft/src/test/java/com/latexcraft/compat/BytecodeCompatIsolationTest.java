package com.latexcraft.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.compat.CompatBytecodeInspector.ClassAudit;
import java.io.IOException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Exhaustive bytecode constant-pool scan over EVERY compiled class in
 * {@code build/classes/java/main} proving ZERO hard classloading of optional mods
 * ({@code fbxskins}, {@code curios}, {@code industrialforegoing}/{@code titanium}, {@code jei},
 * and {@code iris}) outside dedicated guarded soft-bridges or {@code @JeiPlugin} classes.
 */
class BytecodeCompatIsolationTest {

    private static final String MOD_ANNOTATION = "Lnet/neoforged/fml/common/Mod;";
    private static final String EVENT_BUS_SUBSCRIBER_ANNOTATION =
            "Lnet/neoforged/fml/common/EventBusSubscriber;";
    private static final String JEI_PLUGIN_ANNOTATION = "Lmezz/jei/api/JeiPlugin;";

    private static List<ClassAudit> allClasses;
    private static Map<String, ClassAudit> byName;

    @BeforeAll
    static void scanCompiledBytecode() throws IOException {
        allClasses = CompatBytecodeInspector.scanAllMainClasses();
        byName = new LinkedHashMap<>(allClasses.size() * 2);
        for (ClassAudit audit : allClasses) {
            byName.put(audit.internalName(), audit);
        }
        assertTrue(allClasses.size() >= 100,
                "Expected full compiled mod class set (>= 100 classes), found: " + allClasses.size());
    }

    @Test
    void zeroHardReferencesToFbxSkinsOutsideGuardedRuntimeBridge() {
        List<String> leaks = new ArrayList<>();
        for (ClassAudit audit : allClasses) {
            if (audit.hasConstantPoolRefWithPrefix(CompatBytecodeInspector.PREFIX_FBXSKINS)
                    && !CompatBytecodeInspector.matchesAnyBaseOrInner(
                            audit.internalName(), CompatBytecodeInspector.ALLOWED_FBX_BRIDGE_BASES)) {
                leaks.add(audit.internalName() + " -> "
                        + audit.matchingRefs(CompatBytecodeInspector.PREFIX_FBXSKINS));
            }
        }
        assertEquals(List.of(), leaks,
                "Hard dev.fbxskins.* references found outside FbxSkinsRuntime bridge: " + leaks);
    }

    @Test
    void zeroHardReferencesToCuriosOutsideGuardedBridges() {
        List<String> leaks = new ArrayList<>();
        for (ClassAudit audit : allClasses) {
            if (audit.hasConstantPoolRefWithPrefix(CompatBytecodeInspector.PREFIX_CURIOS_VENDOR)
                    && !CompatBytecodeInspector.matchesAnyBaseOrInner(
                            audit.internalName(), CompatBytecodeInspector.ALLOWED_CURIOS_BRIDGE_BASES)) {
                leaks.add(audit.internalName() + " -> "
                        + audit.matchingRefs(CompatBytecodeInspector.PREFIX_CURIOS_VENDOR));
            }
        }
        assertEquals(List.of(), leaks,
                "Hard top.theillusivec4.curios.* references found outside guarded Curios bridges: " + leaks);
    }

    @Test
    void zeroHardReferencesToIndustrialForegoingOrTitaniumAnywhere() {
        List<String> leaks = new ArrayList<>();
        for (ClassAudit audit : allClasses) {
            for (String prefix : List.of(
                    CompatBytecodeInspector.PREFIX_IF_MAIN,
                    CompatBytecodeInspector.PREFIX_IF_LEGACY,
                    CompatBytecodeInspector.PREFIX_TITANIUM
            )) {
                if (audit.hasConstantPoolRefWithPrefix(prefix)) {
                    leaks.add(audit.internalName() + " -> " + audit.matchingRefs(prefix));
                }
            }
        }
        assertEquals(List.of(), leaks,
                "Industrial Foregoing / Titanium integration must have ZERO direct bytecode refs: " + leaks);
    }

    @Test
    void zeroHardReferencesToJeiOutsideJeiPluginCluster() {
        List<String> leaks = new ArrayList<>();
        for (ClassAudit audit : allClasses) {
            if (audit.hasConstantPoolRefWithPrefix(CompatBytecodeInspector.PREFIX_JEI)
                    && !CompatBytecodeInspector.matchesAnyBaseOrInner(
                            audit.internalName(), CompatBytecodeInspector.ALLOWED_JEI_PLUGIN_BASES)) {
                leaks.add(audit.internalName() + " -> "
                        + audit.matchingRefs(CompatBytecodeInspector.PREFIX_JEI));
            }
        }
        assertEquals(List.of(), leaks,
                "Hard mezz.jei.* references found outside @JeiPlugin cluster: " + leaks);

        // Confirm plugin carries @JeiPlugin and none of the JEI-referencing classes carry @Mod / @EventBusSubscriber
        ClassAudit plugin = byName.get("com/latexcraft/compat/jei/LatexCraftJeiPlugin");
        assertNotNull(plugin, "LatexCraftJeiPlugin must be compiled");
        assertTrue(plugin.hasAnnotation(JEI_PLUGIN_ANNOTATION),
                "LatexCraftJeiPlugin must be annotated with @JeiPlugin");

        for (ClassAudit audit : allClasses) {
            if (CompatBytecodeInspector.matchesAnyBaseOrInner(
                    audit.internalName(), CompatBytecodeInspector.ALLOWED_JEI_PLUGIN_BASES)) {
                assertFalse(audit.hasAnnotation(EVENT_BUS_SUBSCRIBER_ANNOTATION),
                        "JEI-referencing class must NOT be @EventBusSubscriber: " + audit.internalName());
                assertFalse(audit.hasAnnotation(MOD_ANNOTATION),
                        "JEI-referencing class must NOT be @Mod: " + audit.internalName());
            }
        }

        // Confirm JEI helper event subscribers have zero mezz.jei.* constant-pool refs
        ClassAudit sync = byName.get("com/latexcraft/compat/jei/LatexJeiRecipeSync");
        assertNotNull(sync, "LatexJeiRecipeSync must be compiled");
        assertFalse(sync.hasConstantPoolRefWithPrefix(CompatBytecodeInspector.PREFIX_JEI),
                "LatexJeiRecipeSync (@EventBusSubscriber) must never reference mezz.jei.*");
        assertFalse(sync.hasConstantPoolRefWithPrefix("net/minecraft/client/"),
                "LatexJeiRecipeSync (common @EventBusSubscriber) must never reference net.minecraft.client.*");

        ClassAudit cache = byName.get("com/latexcraft/compat/jei/client/LatexJeiClientRecipeCache");
        assertNotNull(cache, "LatexJeiClientRecipeCache must be compiled");
        assertFalse(cache.hasConstantPoolRefWithPrefix(CompatBytecodeInspector.PREFIX_JEI),
                "LatexJeiClientRecipeCache (@EventBusSubscriber) must never reference mezz.jei.*");
    }

    @Test
    void zeroHardReferencesToIrisOrOculusShadersAnywhere() {
        List<String> leaks = new ArrayList<>();
        for (ClassAudit audit : allClasses) {
            for (String prefix : List.of(CompatBytecodeInspector.PREFIX_IRIS, "net/coderbot/iris/")) {
                if (audit.hasConstantPoolRefWithPrefix(prefix)) {
                    leaks.add(audit.internalName() + " -> " + audit.matchingRefs(prefix));
                }
            }
        }
        assertEquals(List.of(), leaks,
                "Iris/Oculus shaders integration must remain reflection-only (zero direct bytecode refs): " + leaks);
    }

    @Test
    void everySoftBridgeHasOnlyItsDedicatedGuardedCallerAndZeroUnexpectedReverseRefs() {
        List<String> violations = new ArrayList<>();

        for (ClassAudit audit : allClasses) {
            String caller = audit.internalName();

            for (Map.Entry<String, String> entry :
                    CompatBytecodeInspector.BRIDGE_TO_SOLE_GUARDED_CALLER.entrySet()) {
                String bridgeBase = entry.getKey();
                String soleCallerBase = entry.getValue();

                if (CompatBytecodeInspector.matchesBaseOrInner(caller, bridgeBase)
                        || CompatBytecodeInspector.matchesBaseOrInner(caller, soleCallerBase)) {
                    continue;
                }

                for (String target : audit.referencedInternalClasses()) {
                    if (CompatBytecodeInspector.matchesBaseOrInner(target, bridgeBase)) {
                        violations.add(caller + " illegally references isolated bridge " + target);
                    }
                }
            }

            // No non-JEI class may directly reference any class in the @JeiPlugin cluster
            if (!CompatBytecodeInspector.matchesAnyBaseOrInner(
                    caller, CompatBytecodeInspector.ALLOWED_JEI_PLUGIN_BASES)) {
                for (String target : audit.referencedInternalClasses()) {
                    if (CompatBytecodeInspector.matchesAnyBaseOrInner(
                            target, CompatBytecodeInspector.ALLOWED_JEI_PLUGIN_BASES)) {
                        violations.add(caller + " illegally references @JeiPlugin class " + target);
                    }
                }
            }
        }

        assertEquals(List.of(), violations,
                "Reverse-caller isolation violations detected: " + violations);
    }

    @Test
    void everyOptionalBridgeFacadeGuardsViaModListIsLoaded() {
        List<String> requiredFacades = List.of(
                "com/latexcraft/client/fbx/FbxSkinsBridge",
                "com/latexcraft/compat/curios/CuriosCompat",
                "com/latexcraft/client/fbx/FbxWearableRenderData",
                "com/latexcraft/leash/CollarCuriosBridge",
                "com/latexcraft/compat/ifcompat/IndustrialForegoingCompat"
        );

        for (String facadeName : requiredFacades) {
            ClassAudit facade = byName.get(facadeName);
            assertNotNull(facade, "Expected compat facade class to exist: " + facadeName);
            assertTrue(facade.callsModListIsLoaded(),
                    "Compat facade must guard runtime access with ModList.isLoaded(...): " + facadeName);
            for (String prefix : CompatBytecodeInspector.ALL_OPTIONAL_PREFIXES) {
                assertFalse(facade.hasConstantPoolRefWithPrefix(prefix),
                        "Guarded facade " + facadeName + " must NOT directly reference " + prefix);
            }
        }
    }

    @Test
    void modEntrypointAndAllEventBusSubscribersAreFreeOfOptionalModRefs() {
        List<String> violations = new ArrayList<>();
        int checkedEntrypoints = 0;

        for (ClassAudit audit : allClasses) {
            if (audit.hasAnnotation(MOD_ANNOTATION)
                    || audit.hasAnnotation(EVENT_BUS_SUBSCRIBER_ANNOTATION)) {
                checkedEntrypoints++;
                for (String prefix : CompatBytecodeInspector.ALL_OPTIONAL_PREFIXES) {
                    if (audit.hasConstantPoolRefWithPrefix(prefix)) {
                        violations.add(audit.internalName() + " references " + prefix);
                    }
                }
            }
        }

        assertTrue(checkedEntrypoints >= 3,
                "Expected at least @Mod + 2 @EventBusSubscriber classes, found " + checkedEntrypoints);
        assertEquals(List.of(), violations,
                "@Mod / @EventBusSubscriber classes must have zero optional-mod bytecode refs: " + violations);
    }
}
