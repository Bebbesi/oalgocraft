package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class NourishedReadmeBridgeTest {
    @Test
    void materializesMissingReadmesAndPreservesExistingUserFiles(@TempDir Path tempDir) throws Exception {
        Path existing = tempDir.resolve("COLORS_README.md");
        Files.writeString(existing, "custom user notes", StandardCharsets.UTF_8);

        int written = NourishedReadmeBridge.materializeBundledReadmes(
                tempDir,
                resPath -> new ByteArrayInputStream(("# " + resPath).getBytes(StandardCharsets.UTF_8))
        );

        assertEquals(NourishedReadmeBridge.README_FILES.size() - 1, written);
        assertEquals("custom user notes", Files.readString(existing, StandardCharsets.UTF_8));
        assertTrue(Files.exists(tempDir.resolve("NUTRIENT_CURVES_README.md")));
        assertTrue(Files.readString(tempDir.resolve("NUTRIENT_CURVES_README.md"), StandardCharsets.UTF_8)
                .contains("META-INF/nourished_config_docs/NUTRIENT_CURVES_README.md"));

        // Second invocation is a complete no-op.
        int writtenAgain = NourishedReadmeBridge.materializeBundledReadmes(
                tempDir,
                resPath -> new ByteArrayInputStream("overwrite".getBytes(StandardCharsets.UTF_8))
        );
        assertEquals(0, writtenAgain);
    }

    @Test
    void skipsMissingResourcesGracefully(@TempDir Path tempDir) {
        int written = NourishedReadmeBridge.materializeBundledReadmes(tempDir, resPath -> null);
        assertEquals(0, written);
    }

    @Test
    void materializesOverridesAndItemEditorSubfolderReadmes(@TempDir Path tempDir) {
        int written = NourishedReadmeBridge.materializeAllBundledReadmes(
                tempDir,
                resPath -> new ByteArrayInputStream(("# " + resPath).getBytes(StandardCharsets.UTF_8))
        );
        int expected = NourishedReadmeBridge.README_FILES.size()
                + NourishedReadmeBridge.OVERRIDES_README_FILES.size()
                + NourishedReadmeBridge.ITEM_EDITOR_README_FILES.size();
        assertEquals(expected, written);
        assertTrue(Files.exists(tempDir.resolve("overrides/Read_Me/OVERRIDES_README.md")));
        assertTrue(Files.exists(tempDir.resolve("overrides/Read_Me/EXCLUDED_ITEMS_README.md")));
        assertTrue(Files.exists(tempDir.resolve("item_editor/Read_Me/SOURCE_CLASSIFICATIONS_README.md")));
    }
}
