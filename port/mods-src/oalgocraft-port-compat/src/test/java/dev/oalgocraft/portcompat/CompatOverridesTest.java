package dev.oalgocraft.portcompat;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class CompatOverridesTest {
    private static final Path RESOURCES_ROOT = Path.of("src", "main", "resources");
    private static final Path PACK_ROOT = RESOURCES_ROOT.resolve(Path.of("datapacks", "compat_overrides"));
    private static final Path DATA_ROOT = PACK_ROOT.resolve("data");

    private static final Set<String> LEGACY_PLURAL_DIRS = Set.of(
            "recipes", "loot_tables", "advancements", "structures"
    );

    private static final Set<String> FORBIDDEN_OVERRIDES = Set.of(
            "data/create_dragons_plus/recipe/crafting/fragile_fluid_tank.json",
            "data/create_dragons_plus/recipe/crafting/levitite_fragile_fluid_tank.json",
            "data/create_dragons_plus/advancement/recipes/fragile_fluid_tank.json",
            "data/create_dragons_plus/advancement/recipes/levitite_fragile_fluid_tank.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_brine_to_mekanism_brine.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_chlorine_to_mekanism_chlorine.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_hydrofluoric_acid_to_mekanism_hydrofluoric_acid.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_liquid_hydrogen_to_mekanism_hydrogen.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_oxygen_to_mekanism_oxygen.json",
            "data/oalgocraft/recipe/bridge/rotary/chemica_steam_to_mekanism_steam.json",
            "data/oalgocraft/recipe/bridge/rotary/tfmg_ethylene_to_mekanism_ethene.json"
    );

    private static List<Path> collectJsonFiles(Path root) throws IOException {
        try (Stream<Path> walk = Files.walk(root)) {
            return walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
    }

    private static int readFormatMajor(JsonObject packObj, String key) {
        JsonElement elem = packObj.get(key);
        assertTrue(elem != null && !elem.isJsonNull(), "Missing pack." + key);
        if (elem.isJsonArray()) {
            JsonArray arr = elem.getAsJsonArray();
            assertFalse(arr.isEmpty(), "Empty pack." + key);
            return arr.get(0).getAsInt();
        }
        return elem.getAsInt();
    }

    @Test
    void allOverrideJsonsParseAndUseSingularMc264Paths() throws IOException {
        assertTrue(Files.isDirectory(DATA_ROOT), "Missing compat_overrides data directory: " + DATA_ROOT);
        List<Path> files = collectJsonFiles(DATA_ROOT);
        assertFalse(files.isEmpty(), "Expected at least one compat override JSON");

        List<String> errors = new ArrayList<>();
        for (Path file : files) {
            String rel = PACK_ROOT.relativize(file).toString().replace('\\', '/');
            if (FORBIDDEN_OVERRIDES.contains(rel)) {
                errors.add("Forbidden duplicate/clobber override present: " + rel);
            }
            String[] parts = rel.split("/");
            if (parts.length < 4 || !"data".equals(parts[0])) {
                errors.add("Invalid datapack layout: " + rel);
            } else {
                String registryDir = parts[2];
                if (LEGACY_PLURAL_DIRS.contains(registryDir)) {
                    errors.add("Legacy plural MC directory '" + registryDir + "' in " + rel);
                }
            }
            String text = Files.readString(file, StandardCharsets.UTF_8);
            JsonElement parsed = JsonParser.parseString(text);
            if (!parsed.isJsonObject()) {
                errors.add("Expected JSON object in " + rel);
            }
        }
        assertEquals(List.of(), errors, () -> String.join("\n", errors));
    }

    @Test
    void noRemovedClobberOrDuplicateOverridesRemain() {
        List<String> present = FORBIDDEN_OVERRIDES.stream()
                .filter(rel -> Files.exists(PACK_ROOT.resolve(rel)))
                .sorted()
                .toList();
        assertEquals(List.of(), present, "Removed overrides should stay deleted: " + present);
    }

    @Test
    void packMetadataCoversMc264Format() throws IOException {
        for (Path meta : List.of(RESOURCES_ROOT.resolve("pack.mcmeta"), PACK_ROOT.resolve("pack.mcmeta"))) {
            assertTrue(Files.isRegularFile(meta), "Missing " + meta);
            JsonObject root = JsonParser.parseString(Files.readString(meta, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonObject pack = root.getAsJsonObject("pack");
            int minMajor = readFormatMajor(pack, "min_format");
            int maxMajor = readFormatMajor(pack, "max_format");
            assertTrue(minMajor <= 129 && maxMajor >= 129,
                    meta + " format range [" + minMajor + ", " + maxMajor + "] must cover MC 26.4 format 129");
        }
    }
}
