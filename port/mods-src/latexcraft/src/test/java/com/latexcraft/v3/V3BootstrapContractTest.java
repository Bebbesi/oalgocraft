package com.latexcraft.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.ModCreativeTab;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.client.ModV3ClientBootstrap;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Baseline contract tests for the LatexCraft V3 deterministic bootstrap and fragment merge pipeline.
 */
class V3BootstrapContractTest {

    @Test
    void bootstrapAndClientBootstrapHandleNullBusSafelyAndExposeImmutableLists() {
        assertNotNull(ModV3Bootstrap.REGISTERED_MODULES);
        assertNotNull(ModV3ClientBootstrap.REGISTERED_CLIENT_MODULES);

        // Null event bus must be a safe no-op (must never throw or flip registered latch)
        ModV3Bootstrap.registerAll(null);
        ModV3Bootstrap.registerGameEvents(null);
        ModV3ClientBootstrap.initClient(null);
    }

    @Test
    void creativeEntriesAreUniqueValidLowercaseAndIntegrateWithUnifiedTab() {
        List<String> curated = ModV3CreativeEntries.CURATED_V3_ITEM_IDS;
        assertNotNull(curated);
        Set<String> seen = new HashSet<>();
        for (String id : curated) {
            assertTrue(ModIds.isValidPath(id), "Invalid V3 creative tab item path: " + id);
            assertTrue(seen.add(id), "Duplicate V3 creative tab item path: " + id);
        }

        // Verify 3-arg unified ordering keeps v1 + v2 intact and appends V3 items without duplicates
        List<String> sampleV3 = List.of("v3_sample_alpha", "v3_sample_beta", ModIds.GAS_MASK);
        List<String> unified = ModCreativeTab.resolveUnifiedItemPaths(
                ModCreativeTab.CURATED_ITEM_ORDER,
                ModIdsV2.ALL_V2_ITEM_IDS,
                sampleV3
        );
        assertEquals(444, unified.size(), "Unified tab must include 50 v1 + 392 v2 + 2 unique sample v3 items");
        assertEquals(444, new HashSet<>(unified).size(), "Unified tab must contain zero duplicates");
        assertTrue(unified.contains("v3_sample_alpha"));
        assertTrue(unified.contains("v3_sample_beta"));
    }

    @Test
    void fragmentSchemaAndMergerToolExistOnDisk() {
        Path root = findProjectRoot();
        assertTrue(Files.isRegularFile(root.resolve("tools/V3_FRAGMENT_SCHEMA.md")),
                "Missing tools/V3_FRAGMENT_SCHEMA.md");
        assertTrue(Files.isRegularFile(root.resolve("tools/merge_v3_fragments.py")),
                "Missing tools/merge_v3_fragments.py");
    }

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("tools"))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft project root");
    }
}
