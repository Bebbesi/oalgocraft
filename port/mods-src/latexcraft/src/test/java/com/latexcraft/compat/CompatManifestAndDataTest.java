package com.latexcraft.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import java.util.zip.ZipFile;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Verifies {@code META-INF/neoforge.mods.toml} optional dependency declarations, all conditional
 * recipe JSONs ({@code neoforge:conditions} / {@code neoforge:mod_loaded}), valid optional mod
 * item/fluid IDs (verified directly against staged MC 26.4 optional JARs), tag safety, and Curios
 * slot datapack declarations.
 */
class CompatManifestAndDataTest {

    static final Set<String> OPTIONAL_MOD_IDS = Set.of(
            ModIds.MOD_INDUSTRIAL_FOREGOING,
            ModIds.MOD_CURIOS,
            ModIds.MOD_FBXSKINS,
            ModIds.MOD_JEI
    );

    static final Set<String> OPTIONAL_NAMESPACES = Set.of(
            ModIds.MOD_INDUSTRIAL_FOREGOING,
            ModIds.MOD_TITANIUM,
            ModIds.MOD_CURIOS,
            ModIds.MOD_FBXSKINS,
            ModIds.MOD_JEI
    );

    /** Verified registered Industrial Foregoing 26.4 latex/rubber/plastic item & fluid IDs. */
    private static final Set<String> CANONICAL_IF_26_4_IDS = Set.of(
            "industrialforegoing:dryrubber",
            "industrialforegoing:plastic",
            "industrialforegoing:latex_bucket",
            "industrialforegoing:latex",
            "industrialforegoing:latex_processing_unit"
    );

    private static final Pattern TOML_KEY_VALUE = Pattern.compile("^\\s*([a-zA-Z0-9_]+)\\s*=\\s*\"([^\"]*)\"\\s*$");

    private static Path projectRoot;
    private static Set<String> validIfItemIds;
    private static Set<String> validCuriosSlots;

    @BeforeAll
    static void initFixtures() throws IOException {
        projectRoot = CompatBytecodeInspector.locateProjectRoot();
        validIfItemIds = loadVerifiedIfItemIds(projectRoot);
        validCuriosSlots = loadVerifiedCuriosSlots(projectRoot);
    }

    @Test
    void modsTomlDeclaresAllFourOptionalModsAsOptionalNeverRequired() throws IOException {
        Path sourceToml = projectRoot.resolve("src/main/resources/META-INF/neoforge.mods.toml");
        assertTrue(Files.isRegularFile(sourceToml), "Missing neoforge.mods.toml at " + sourceToml);
        assertModsTomlValid(sourceToml);

        // Also validate the Gradle-expanded processed copy when present
        Path processedToml = projectRoot.resolve("build/resources/main/META-INF/neoforge.mods.toml");
        if (Files.isRegularFile(processedToml)) {
            String expanded = Files.readString(processedToml, StandardCharsets.UTF_8);
            assertFalse(expanded.contains("${"),
                    "Processed neoforge.mods.toml still contains unexpanded placeholders: " + processedToml);
            assertModsTomlValid(processedToml);
        }
    }

    private static void assertModsTomlValid(Path tomlPath) throws IOException {
        List<Map<String, String>> deps = parseDependencyTables(tomlPath);
        assertFalse(deps.isEmpty(), "No [[dependencies.latexcraft]] entries found in " + tomlPath);

        Map<String, Map<String, String>> byModId = new LinkedHashMap<>();
        for (Map<String, String> dep : deps) {
            String modId = dep.get("modId");
            assertNotNull(modId, "Dependency entry missing modId in " + tomlPath);
            assertFalse(byModId.containsKey(modId),
                    "Duplicate [[dependencies.latexcraft]] entry for modId='" + modId + "' in " + tomlPath);
            byModId.put(modId, dep);
        }

        // Core platform deps must be required
        for (String requiredMod : List.of("neoforge", "minecraft")) {
            Map<String, String> entry = byModId.get(requiredMod);
            assertNotNull(entry, "Missing required platform dependency: " + requiredMod);
            assertEquals("required", entry.get("type"),
                    "Platform dependency " + requiredMod + " must have type=\"required\"");
        }

        // All 4 optional mods MUST be present and explicitly type="optional", never required
        for (String optionalMod : OPTIONAL_MOD_IDS) {
            Map<String, String> entry = byModId.get(optionalMod);
            assertNotNull(entry, "Missing optional dependency declaration for '" + optionalMod + "' in " + tomlPath);
            assertEquals("optional", entry.get("type"),
                    "Optional mod '" + optionalMod + "' must have type=\"optional\" (NEVER required!)");
            assertNotNull(entry.get("versionRange"),
                    "Optional mod '" + optionalMod + "' must define a versionRange");
            assertFalse(entry.get("versionRange").isBlank(),
                    "Optional mod '" + optionalMod + "' versionRange must not be blank");
            String ordering = entry.get("ordering");
            assertTrue(Set.of("NONE", "BEFORE", "AFTER").contains(ordering),
                    "Invalid ordering '" + ordering + "' for " + optionalMod);
            String side = entry.get("side");
            assertTrue(Set.of("BOTH", "CLIENT", "SERVER").contains(side),
                    "Invalid side '" + side + "' for " + optionalMod);
        }

        // Ensure NO unexpected required dependency slipped in
        for (Map.Entry<String, Map<String, String>> e : byModId.entrySet()) {
            if ("required".equals(e.getValue().get("type"))) {
                assertTrue(Set.of("neoforge", "minecraft").contains(e.getKey()),
                        "Unexpected required dependency would break standalone launch: " + e.getKey());
            }
        }
    }

    @Test
    void allConditionalRecipesHaveValidNeoForgeConditionsAndRealOptionalModIds() throws IOException {
        Path recipeDir = projectRoot.resolve("src/main/resources/data/latexcraft/recipe");
        assertTrue(Files.isDirectory(recipeDir), "Recipe directory missing: " + recipeDir);

        List<Path> recipeFiles;
        try (Stream<Path> stream = Files.walk(recipeDir)) {
            recipeFiles = stream
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
        assertTrue(recipeFiles.size() >= 60,
                "Expected full standalone + compat recipe set (>= 60), found " + recipeFiles.size());

        int conditionalCount = 0;
        int standaloneCount = 0;
        Set<String> validOwnContent = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        validOwnContent.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);
        validOwnContent.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3CanonicalIds());

        for (Path recipeFile : recipeFiles) {
            String raw = Files.readString(recipeFile, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "Recipe JSON must not contain UTF-8 BOM: " + recipeFile);
            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            String fileName = recipeFile.getFileName().toString();

            // Gather all namespaced resource IDs referenced in this recipe (excluding neoforge:conditions)
            Set<String> referencedIds = new HashSet<>();
            collectResourceIds(root, referencedIds);

            Set<String> referencedOptionalMods = new HashSet<>();
            for (String id : referencedIds) {
                int colon = id.indexOf(':');
                if (colon > 0) {
                    String ns = id.substring(0, colon);
                    if (ns.startsWith("#")) {
                        ns = ns.substring(1);
                    }
                    if (OPTIONAL_NAMESPACES.contains(ns)) {
                        referencedOptionalMods.add(ns);
                    }
                }
            }

            boolean hasConditions = root.has("neoforge:conditions");
            if (hasConditions) {
                conditionalCount++;
                JsonElement condElem = root.get("neoforge:conditions");
                assertTrue(condElem.isJsonArray(),
                        "neoforge:conditions must be a JSON array in " + fileName);
                JsonArray condArray = condElem.getAsJsonArray();
                assertFalse(condArray.isEmpty(),
                        "neoforge:conditions must not be empty in " + fileName);

                Set<String> guardedModIds = new HashSet<>();
                for (JsonElement elem : condArray) {
                    assertTrue(elem.isJsonObject(), "Condition entry must be a JSON object in " + fileName);
                    JsonObject cond = elem.getAsJsonObject();
                    assertTrue(cond.has("type"), "Condition missing 'type' in " + fileName);
                    String type = cond.get("type").getAsString();
                    assertTrue(type.startsWith("neoforge:"),
                            "Condition type must be in neoforge: namespace in " + fileName + ": " + type);
                    if ("neoforge:mod_loaded".equals(type)) {
                        assertTrue(cond.has("modid"),
                                "neoforge:mod_loaded missing 'modid' field in " + fileName);
                        String modId = cond.get("modid").getAsString();
                        assertTrue(ModIds.isValidPath(modId),
                                "Invalid modid in neoforge:mod_loaded in " + fileName + ": " + modId);
                        guardedModIds.add(modId);
                    }
                }

                // Every referenced optional mod namespace MUST be guarded by neoforge:mod_loaded
                for (String optNs : referencedOptionalMods) {
                    assertTrue(guardedModIds.contains(optNs),
                            "Recipe " + fileName + " references '" + optNs
                                    + "' without a matching neoforge:mod_loaded condition!");
                }
            } else {
                standaloneCount++;
                assertEquals(Set.of(), referencedOptionalMods,
                        "Unguarded standalone recipe " + fileName
                                + " illegally references optional mod namespace(s): " + referencedOptionalMods);
            }

            // Validate EVERY optional mod ID referenced in this recipe actually exists in the 26.4 optional mod JAR
            for (String id : referencedIds) {
                if (id.startsWith("industrialforegoing:")) {
                    assertFalse("industrialforegoing:tinydryrubber".equals(id),
                            "Removed legacy ID industrialforegoing:tinydryrubber must not appear in " + fileName);
                    assertTrue(validIfItemIds.contains(id),
                            "Invalid Industrial Foregoing 26.4 ID '" + id + "' in " + fileName
                                    + " (not registered in Titanium-Suite-26.4.jar!)");
                }
                if (id.startsWith("latexcraft:")) {
                    String path = id.substring("latexcraft:".length());
                    // Allow registered custom recipe types/serializers, verify concrete item/block/fluid paths
                    if (!Set.of(
                            ModIds.VULCANIZER_RECIPE,
                            "gas_mask_recharge",
                            "special_latex_dye",
                            "special_latex_polish"
                    ).contains(path)) {
                        assertTrue(validOwnContent.contains(path),
                                "Unknown latexcraft ID '" + id + "' in " + fileName);
                    }
                }
            }
        }

        assertTrue(conditionalCount >= 6,
                "Expected at least 6 conditional IF recipes, found " + conditionalCount);
        assertTrue(standaloneCount >= 55,
                "Expected at least 55 standalone recipes (playable with 0 optional mods), found " + standaloneCount);
    }

    @Test
    void tagsContainZeroUnguardedOptionalModEntriesAndCuriosDatapackMatchesCurios26_4() throws IOException {
        Path dataDir = projectRoot.resolve("src/main/resources/data");

        // 1. Verify ALL tag files have zero hard references to optional mod items/fluids
        List<Path> tagFiles;
        try (Stream<Path> walk = Files.walk(dataDir)) {
            tagFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.toString().replace('\\', '/').contains("/tags/"))
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
        assertFalse(tagFiles.isEmpty(), "Expected data tag JSON files under " + dataDir);

        for (Path tagFile : tagFiles) {
            JsonObject obj = JsonParser.parseString(Files.readString(tagFile, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertTrue(obj.has("values") && obj.get("values").isJsonArray(),
                    "Tag missing values array: " + tagFile);
            for (JsonElement elem : obj.getAsJsonArray("values")) {
                if (elem.isJsonPrimitive()) {
                    String val = elem.getAsString();
                    String ns = extractNamespace(val);
                    assertFalse(OPTIONAL_NAMESPACES.contains(ns),
                            "Required tag entry '" + val + "' in " + tagFile
                                    + " would fail to load when optional mod '" + ns + "' is absent! "
                                    + "Use {\"id\": ..., \"required\": false} instead.");
                } else if (elem.isJsonObject()) {
                    JsonObject entryObj = elem.getAsJsonObject();
                    String id = entryObj.get("id").getAsString();
                    String ns = extractNamespace(id);
                    if (OPTIONAL_NAMESPACES.contains(ns)) {
                        assertTrue(entryObj.has("required") && !entryObj.get("required").getAsBoolean(),
                                "Optional mod tag entry '" + id + "' in " + tagFile
                                        + " MUST declare \"required\": false!");
                    }
                }
            }
        }

        // 2. Verify Curios player slot config & slot item tags match Curios-Suite-26.4.jar
        Path curiosPlayer = dataDir.resolve("latexcraft/curios/entities/player.json");
        assertTrue(Files.isRegularFile(curiosPlayer), "Missing Curios entity slot file: " + curiosPlayer);
        JsonObject playerObj = JsonParser.parseString(Files.readString(curiosPlayer, StandardCharsets.UTF_8))
                .getAsJsonObject();
        assertTrue(playerObj.has("slots") && playerObj.get("slots").isJsonArray(),
                "Curios player.json missing slots array");

        Set<String> declaredSlots = new HashSet<>();
        for (JsonElement slotElem : playerObj.getAsJsonArray("slots")) {
            String slot = slotElem.getAsString();
            declaredSlots.add(slot);
            assertTrue(validCuriosSlots.contains(slot),
                    "Curios slot '" + slot + "' in player.json does not exist in Curios-Suite-26.4.jar!");
            Path slotTag = dataDir.resolve("curios/tags/item/" + slot + ".json");
            assertTrue(Files.isRegularFile(slotTag),
                    "Missing Curios item tag for declared slot '" + slot + "': " + slotTag);
        }
        assertEquals(Set.of("head", "necklace", "body", "hands", "feet"), declaredSlots,
                "Expected all 5 LatexCraft Curios slots declared in player.json");
    }

    static List<Map<String, String>> parseDependencyTables(Path tomlPath) throws IOException {
        List<String> lines = Files.readAllLines(tomlPath, StandardCharsets.UTF_8);
        List<Map<String, String>> deps = new ArrayList<>();
        Map<String, String> current = null;

        for (String rawLine : lines) {
            String line = rawLine.trim();
            if (line.isEmpty() || line.startsWith("#")) {
                continue;
            }
            if (line.startsWith("[")) {
                if ("[[dependencies.latexcraft]]".equals(line)) {
                    current = new HashMap<>();
                    deps.add(current);
                } else {
                    current = null;
                }
                continue;
            }
            if (current != null) {
                Matcher m = TOML_KEY_VALUE.matcher(line);
                if (m.matches()) {
                    current.put(m.group(1), m.group(2));
                }
            }
        }
        return deps;
    }

    static void collectResourceIds(JsonObject obj, Set<String> out) {
        for (Map.Entry<String, JsonElement> entry : obj.entrySet()) {
            String key = entry.getKey();
            if ("neoforge:conditions".equals(key) || "group".equals(key) || "category".equals(key)
                    || "pattern".equals(key)) {
                continue;
            }
            collectResourceIdsFromElement(entry.getValue(), out);
        }
    }

    private static void collectResourceIdsFromElement(JsonElement elem, Set<String> out) {
        if (elem == null || elem.isJsonNull()) {
            return;
        }
        if (elem.isJsonPrimitive() && elem.getAsJsonPrimitive().isString()) {
            String s = elem.getAsString();
            if (s.contains(":") && !s.startsWith("#")) {
                out.add(s);
            }
        } else if (elem.isJsonArray()) {
            for (JsonElement child : elem.getAsJsonArray()) {
                collectResourceIdsFromElement(child, out);
            }
        } else if (elem.isJsonObject()) {
            collectResourceIds(elem.getAsJsonObject(), out);
        }
    }

    private static String extractNamespace(String idOrTag) {
        String clean = idOrTag.startsWith("#") ? idOrTag.substring(1) : idOrTag;
        int colon = clean.indexOf(':');
        return colon > 0 ? clean.substring(0, colon) : "minecraft";
    }

    private static Set<String> loadVerifiedIfItemIds(Path root) throws IOException {
        Set<String> ids = new HashSet<>(CANONICAL_IF_26_4_IDS);
        Path jarPath = root.resolve("libs/Titanium-Suite-26.4.jar");
        if (Files.isRegularFile(jarPath)) {
            ids.clear();
            // Known IF 26.4 fluid IDs verified via ModuleCore.LATEX
            ids.add("industrialforegoing:latex");
            ids.add("industrialforegoing:latex_flowing");
            try (ZipFile zip = new ZipFile(jarPath.toFile())) {
                zip.stream().forEach(entry -> {
                    String name = entry.getName();
                    if (name.startsWith("assets/industrialforegoing/items/") && name.endsWith(".json")) {
                        String item = name.substring(
                                "assets/industrialforegoing/items/".length(),
                                name.length() - ".json".length());
                        ids.add("industrialforegoing:" + item);
                    }
                });
            }
        }
        return ids;
    }

    private static Set<String> loadVerifiedCuriosSlots(Path root) throws IOException {
        Set<String> slots = new HashSet<>(Set.of("head", "necklace", "body", "hands", "feet", "ring", "belt", "back", "charm", "bracelet", "curio"));
        Path jarPath = root.resolve("libs/Curios-Suite-26.4.jar");
        if (Files.isRegularFile(jarPath)) {
            slots.clear();
            try (ZipFile zip = new ZipFile(jarPath.toFile())) {
                zip.stream().forEach(entry -> {
                    String name = entry.getName();
                    if (name.startsWith("data/curios/curios/slots/") && name.endsWith(".json")) {
                        String slot = name.substring(
                                "data/curios/curios/slots/".length(),
                                name.length() - ".json".length());
                        slots.add(slot);
                    }
                });
            }
        }
        return slots;
    }
}
