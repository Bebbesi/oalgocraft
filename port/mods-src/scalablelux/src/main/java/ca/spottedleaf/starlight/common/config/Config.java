package ca.spottedleaf.starlight.common.config;

import ca.spottedleaf.starlight.common.thread.SchedulingUtil;
import net.neoforged.fml.loading.FMLPaths;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Properties;

public class Config {
    private static final Logger LOGGER = LogManager.getLogger();

    public static final int PARALLELISM;

    static {
        final Properties properties = new Properties();
        final Properties newProperties = new Properties();
        Path configDir;
        try {
            configDir = FMLPaths.CONFIGDIR.get();
        } catch (Throwable t) {
            configDir = Path.of("config");
        }
        final Path path = configDir.resolve("scalablelux.properties");
        final boolean fileExists = Files.isRegularFile(path);
        if (fileExists) {
            try {
                properties.putAll(loadPropertiesFile(path));
            } catch (IOException e) {
                LOGGER.warn("Failed to read scalablelux.properties; using defaults: {}", e.toString());
            }
        }

        final int availableProcessors = Runtime.getRuntime().availableProcessors();
        if (!SchedulingUtil.isExternallyManaged()) {
            final int configured = getInt(properties, newProperties, "parallelism", -1);
            PARALLELISM = clampParallelism(configured, availableProcessors);
        } else {
            PARALLELISM = clampParallelism(-1, availableProcessors);
        }

        if (!newProperties.isEmpty() && (!fileExists || !newProperties.equals(properties))) {
            try {
                if (path.getParent() != null) {
                    Files.createDirectories(path.getParent());
                }
                try (OutputStream out = Files.newOutputStream(path, StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING)) {
                    newProperties.store(out, "Configuration file for ScalableLux");
                }
            } catch (IOException e) {
                LOGGER.warn("Failed to write scalablelux.properties: {}", e.toString());
            }
        }
    }

    public static void init() {
    }

    public static int clampParallelism(int configured, int availableProcessors) {
        final int cpus = Math.max(1, availableProcessors);
        final int maxParallelism = Math.min(64, Math.max(1, cpus * 2));
        if (configured < 1) {
            return Math.min(maxParallelism, Math.max(1, cpus / 3));
        }
        return Math.min(configured, maxParallelism);
    }

    public static Properties loadPropertiesFile(Path path) throws IOException {
        final Properties loaded = new Properties();
        try (InputStream in = Files.newInputStream(path)) {
            loaded.load(in);
        }
        return loaded;
    }

    private static int getInt(Properties properties, Properties newProperties, String key, int def) {
        final String raw = properties.getProperty(key);
        if (raw == null || raw.isBlank()) {
            newProperties.setProperty(key, String.valueOf(def));
            return def;
        }
        try {
            final int i = Integer.parseInt(raw.trim());
            newProperties.setProperty(key, String.valueOf(i));
            return i;
        } catch (NumberFormatException e) {
            newProperties.setProperty(key, String.valueOf(def));
            return def;
        }
    }
}
