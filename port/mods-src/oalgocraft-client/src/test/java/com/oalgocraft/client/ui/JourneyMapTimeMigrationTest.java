package com.oalgocraft.client.ui;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class JourneyMapTimeMigrationTest {
    @Test
    void migratesLegacyGameTimeAndIsIdempotent(@TempDir Path tempDir) throws Exception {
        Path cfgDir = tempDir.resolve("journeymap/config/6.0");
        Files.createDirectories(cfgDir);
        Path minimap1 = cfgDir.resolve("journeymap.minimap.config");
        Path minimap2 = cfgDir.resolve("journeymap.minimap2.config");
        String sample = "{\n  \"info2Label\": \"jm.theme.labelsource.gametime\",\n  \"infoSlotTimeFormat\": \"HH:mm:ss\"\n}\n";
        Files.writeString(minimap1, sample, StandardCharsets.UTF_8);
        Files.writeString(minimap2, sample, StandardCharsets.UTF_8);

        assertEquals(2, JourneyMapTimeMigration.migrate(tempDir));
        String out1 = Files.readString(minimap1, StandardCharsets.UTF_8);
        assertTrue(out1.contains("\"info2Label\": \"jm.theme.labelsource.gametime.real\""));
        assertTrue(out1.contains("\"infoSlotTimeFormat\": \"HH:mm\""));

        // Second run is a no-op (idempotent)
        assertEquals(0, JourneyMapTimeMigration.migrate(tempDir));
    }

    @Test
    void preservesCustomUserLabel(@TempDir Path tempDir) throws Exception {
        Path cfgDir = tempDir.resolve("journeymap/config/6.0");
        Files.createDirectories(cfgDir);
        Path minimap1 = cfgDir.resolve("journeymap.minimap.config");
        String custom = "{\n  \"info2Label\": \"jm.theme.labelsource.fps\",\n  \"infoSlotTimeFormat\": \"HH:mm:ss\"\n}\n";
        Files.writeString(minimap1, custom, StandardCharsets.UTF_8);

        assertEquals(0, JourneyMapTimeMigration.migrate(tempDir));
        assertEquals(custom, Files.readString(minimap1, StandardCharsets.UTF_8));
    }
}
