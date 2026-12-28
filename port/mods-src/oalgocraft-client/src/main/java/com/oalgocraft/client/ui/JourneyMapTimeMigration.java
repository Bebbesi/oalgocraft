package com.oalgocraft.client.ui;

import com.mojang.logging.LogUtils;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;

/**
 * One-shot client startup migration that aligns JourneyMap's minimap time slot with the
 * actual day/night cycle ({@code jm.theme.labelsource.gametime.real}, where 06:00 = sunrise,
 * 12:00 = noon, 18:00 = sunset, 00:00 = midnight) instead of the legacy 20-minute elapsed-since-dawn
 * timer ({@code jm.theme.labelsource.gametime}).
 */
public final class JourneyMapTimeMigration {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final String OLD_LABEL = "\"info2Label\": \"jm.theme.labelsource.gametime\"";
    private static final String NEW_LABEL = "\"info2Label\": \"jm.theme.labelsource.gametime.real\"";
    private static final String OLD_FMT = "\"infoSlotTimeFormat\": \"HH:mm:ss\"";
    private static final String NEW_FMT = "\"infoSlotTimeFormat\": \"HH:mm\"";
    private static final List<String> CONFIG_FILES = List.of(
            "journeymap.minimap.config",
            "journeymap.minimap2.config"
    );

    private JourneyMapTimeMigration() {
    }

    public static void migrateDefault() {
        try {
            Path gameDir = FMLPaths.GAMEDIR.get();
            if (gameDir == null) {
                return;
            }
            int migrated = migrate(gameDir);
            if (migrated > 0) {
                LOGGER.info("[oalgocraft_client] JourneyMapTimeMigration aligned {} minimap config(s) to gametime.real",
                        migrated);
            }
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft_client] JourneyMapTimeMigration skipped due to error: {}", t.toString());
        }
    }

    public static int migrate(Path gameDir) throws IOException {
        if (gameDir == null) {
            return 0;
        }
        Path jmDir = gameDir.resolve("journeymap").resolve("config").resolve("6.0");
        if (!Files.isDirectory(jmDir)) {
            return 0;
        }
        int count = 0;
        for (String name : CONFIG_FILES) {
            Path file = jmDir.resolve(name);
            if (!Files.isRegularFile(file)) {
                continue;
            }
            String content = Files.readString(file, StandardCharsets.UTF_8);
            if (!content.contains(OLD_LABEL)) {
                continue;
            }
            String updated = content.replace(OLD_LABEL, NEW_LABEL);
            if (updated.contains(OLD_FMT)) {
                updated = updated.replace(OLD_FMT, NEW_FMT);
            }
            if (!updated.equals(content)) {
                Files.writeString(file, updated, StandardCharsets.UTF_8);
                count++;
            }
        }
        return count;
    }
}
