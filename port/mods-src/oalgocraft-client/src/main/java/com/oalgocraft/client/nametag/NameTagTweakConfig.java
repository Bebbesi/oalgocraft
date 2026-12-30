package com.oalgocraft.client.nametag;

import java.io.BufferedReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.Properties;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import net.neoforged.fml.loading.FMLPaths;

public final class NameTagTweakConfig {
    private static final String FILE_NAME = "oalgo-nametag-tweak.properties";
    // Poll passively every 30s during gameplay; Options/NameTag screens trigger immediate checks.
    private static final long RELOAD_CHECK_NS = 30_000_000_000L;
    private static final Object FILE_LOCK = new Object();
    private static final AtomicBoolean RELOAD_IN_FLIGHT = new AtomicBoolean(false);

    public record ConfigSnapshot(
            float scale,
            float backgroundOpacity,
            boolean dropShadow,
            boolean vrcPillStyle,
            boolean vrcVoiceIcon,
            float voiceIconOffsetX,
            float pillOffsetY,
            boolean showInMenu,
            boolean showSelfNameTag,
            UiTheme uiTheme,
            TextColorPreset textColor,
            float plateOpacity) {
        public static final ConfigSnapshot DEFAULTS = new ConfigSnapshot(
                0.62f, 0.0f, true, true, true, 7.2f, 0.0f, true, true,
                UiTheme.VRCHAT, TextColorPreset.THEME, 1.0f);

        public int effectiveTextRgb() {
            return textColor.rgb >= 0 ? textColor.rgb : uiTheme.defaultTextRgb;
        }

        public int resolveTextArgb(int originalArgb) {
            int alpha = originalArgb & 0xFF000000;
            if (textColor != TextColorPreset.THEME) {
                return alpha | textColor.rgb;
            }
            if ((originalArgb & 0x00FFFFFF) == 0x00FFFFFF) {
                return alpha | uiTheme.defaultTextRgb;
            }
            return originalArgb;
        }

        public int plateTintArgb(float alphaMultiplier) {
            float clampedOpacity = Math.max(0.30f, Math.min(1.00f, plateOpacity));
            int a = Math.max(0, Math.min(255, Math.round(clampedOpacity * alphaMultiplier * 255.0f)));
            return (a << 24) | 0x00FFFFFF;
        }
    }

    public static volatile float scale = 0.62f;
    public static volatile float backgroundOpacity = 0.0f;
    public static volatile boolean dropShadow = true;
    public static volatile boolean vrcPillStyle = true;
    public static volatile boolean vrcVoiceIcon = true;
    public static volatile float voiceIconOffsetX = 7.2f;
    public static volatile float pillOffsetY = 0.0f;
    public static volatile boolean showInMenu = true;
    public static volatile boolean showSelfNameTag = true;
    public static volatile UiTheme uiTheme = UiTheme.VRCHAT;
    public static volatile TextColorPreset textColor = TextColorPreset.THEME;
    public static volatile float plateOpacity = 1.0f;

    private static volatile ConfigSnapshot currentSnapshot = ConfigSnapshot.DEFAULTS;
    private static volatile Path testConfigDirOverride = null;
    private static volatile Path cachedConfigPath = null;
    private static final AtomicLong lastCheckNs = new AtomicLong(0L);
    private static volatile long lastModifiedMs = -1L;

    private NameTagTweakConfig() {}

    public static ConfigSnapshot snapshot() {
        return currentSnapshot;
    }

    static void setConfigDirForTest(Path dir) {
        testConfigDirOverride = dir;
        lastCheckNs.set(0L);
        lastModifiedMs = -1L;
    }

    public static void load() {
        Path path = configPath();
        if (path == null) return;
        synchronized (FILE_LOCK) {
            try {
                if (!Files.isRegularFile(path)) {
                    save();
                    return;
                }
                readFile(path);
            } catch (IOException ignored) {}
        }
    }

    /** Forces an immediate async disk check (e.g. when opening Options or NameTag settings). */
    public static void triggerReloadCheck() {
        lastCheckNs.set(0L);
        maybeReload();
    }

    public static void maybeReload() {
        long now = System.nanoTime();
        long prev = lastCheckNs.get();
        if (prev != 0L && now - prev < RELOAD_CHECK_NS) return;
        if (!lastCheckNs.compareAndSet(prev, now)) return;
        Path path = configPath();
        if (path == null) return;
        if (testConfigDirOverride != null) {
            checkAndReloadFromDisk(path);
            return;
        }
        if (RELOAD_IN_FLIGHT.compareAndSet(false, true)) {
            CompletableFuture.runAsync(() -> {
                try {
                    checkAndReloadFromDisk(path);
                } finally {
                    RELOAD_IN_FLIGHT.set(false);
                }
            });
        }
    }

    private static void checkAndReloadFromDisk(Path path) {
        synchronized (FILE_LOCK) {
            try {
                if (!Files.isRegularFile(path)) return;
                long mod = Files.getLastModifiedTime(path).toMillis();
                if (mod != lastModifiedMs) readFile(path);
            } catch (IOException ignored) {}
        }
    }

    public static int effectiveTextRgb() {
        TextColorPreset p = textColor;
        return p.rgb >= 0 ? p.rgb : uiTheme.defaultTextRgb;
    }

    public static int resolveTextArgb(int originalArgb) {
        int alpha = originalArgb & 0xFF000000;
        TextColorPreset p = textColor;
        if (p != TextColorPreset.THEME) {
            return alpha | p.rgb;
        }
        if ((originalArgb & 0x00FFFFFF) == 0x00FFFFFF) {
            return alpha | uiTheme.defaultTextRgb;
        }
        return originalArgb;
    }

    public static int plateTintArgb(float alphaMultiplier) {
        float clampedOpacity = Math.max(0.30f, Math.min(1.00f, plateOpacity));
        int a = Math.max(0, Math.min(255, Math.round(clampedOpacity * alphaMultiplier * 255.0f)));
        return (a << 24) | 0x00FFFFFF;
    }

    public static void syncSnapshotFromFields() {
        currentSnapshot = new ConfigSnapshot(
                scale,
                backgroundOpacity,
                dropShadow,
                vrcPillStyle,
                vrcVoiceIcon,
                voiceIconOffsetX,
                pillOffsetY,
                showInMenu,
                showSelfNameTag,
                uiTheme,
                textColor,
                plateOpacity);
    }

    public static void resetDefaults() {
        synchronized (FILE_LOCK) {
            ConfigSnapshot defaults = ConfigSnapshot.DEFAULTS;
            applySnapshotToFields(defaults);
            currentSnapshot = defaults;
            save();
        }
    }

    private static void applySnapshotToFields(ConfigSnapshot snap) {
        scale = snap.scale();
        backgroundOpacity = snap.backgroundOpacity();
        dropShadow = snap.dropShadow();
        vrcPillStyle = snap.vrcPillStyle();
        vrcVoiceIcon = snap.vrcVoiceIcon();
        voiceIconOffsetX = snap.voiceIconOffsetX();
        pillOffsetY = snap.pillOffsetY();
        showInMenu = snap.showInMenu();
        showSelfNameTag = snap.showSelfNameTag();
        uiTheme = snap.uiTheme();
        textColor = snap.textColor();
        plateOpacity = snap.plateOpacity();
    }

    public static void save() {
        Path path = configPath();
        if (path == null) return;
        synchronized (FILE_LOCK) {
            ConfigSnapshot snap = new ConfigSnapshot(
                    scale, backgroundOpacity, dropShadow, vrcPillStyle, vrcVoiceIcon,
                    voiceIconOffsetX, pillOffsetY, showInMenu, showSelfNameTag,
                    uiTheme, textColor, plateOpacity);
            currentSnapshot = snap;
            Path tmp = null;
            try {
                Path parent = path.getParent();
                if (parent != null) {
                    Files.createDirectories(parent);
                }
                String content = String.join("\n",
                    "# Configurazione locale OalgoCraft HUD & NameTag Themes",
                    "# Modificabile dal menu ESC -> Opzioni -> icona sotto Distant Horizons!",
                    "uiTheme=" + snap.uiTheme().key,
                    "textColor=" + snap.textColor().key,
                    "plateOpacity=" + fmt(snap.plateOpacity()),
                    "scale=" + fmt(snap.scale()),
                    "backgroundOpacity=" + fmt(snap.backgroundOpacity()),
                    "dropShadow=" + snap.dropShadow(),
                    "vrcPillStyle=" + snap.vrcPillStyle(),
                    "vrcVoiceIcon=" + snap.vrcVoiceIcon(),
                    "voiceIconOffsetX=" + fmt(snap.voiceIconOffsetX()),
                    "pillOffsetY=" + fmt(snap.pillOffsetY()),
                    "showInMenu=" + snap.showInMenu(),
                    "showSelfNameTag=" + snap.showSelfNameTag(),
                    ""
                );
                tmp = path.resolveSibling(FILE_NAME + ".tmp." + ProcessHandle.current().pid() + "." + Thread.currentThread().threadId());
                Files.writeString(tmp, content, StandardCharsets.UTF_8);
                try {
                    Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING);
                }
                tmp = null;
                lastModifiedMs = Files.getLastModifiedTime(path).toMillis();
                lastCheckNs.set(System.nanoTime());
            } catch (IOException ignored) {
            } finally {
                if (tmp != null) {
                    try {
                        Files.deleteIfExists(tmp);
                    } catch (IOException ignored) {}
                }
            }
        }
    }

    private static String fmt(float v) { return String.format(Locale.ROOT, "%.2f", v); }

    private static Path configPath() {
        Path override = testConfigDirOverride;
        if (override != null) return override.resolve(FILE_NAME);
        Path cached = cachedConfigPath;
        if (cached != null) return cached;
        try {
            Path cfgDir = FMLPaths.CONFIGDIR.get();
            if (cfgDir != null) {
                Path resolved = cfgDir.resolve(FILE_NAME);
                cachedConfigPath = resolved;
                return resolved;
            }
            return null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static void readFile(Path path) throws IOException {
        Properties props = new Properties();
        try (BufferedReader reader = Files.newBufferedReader(path, StandardCharsets.UTF_8)) { props.load(reader); }
        ConfigSnapshot parsed = new ConfigSnapshot(
                clampFloat(props.getProperty("scale"), 0.62f, 0.25f, 1.50f),
                clampFloat(props.getProperty("backgroundOpacity"), 0.0f, 0.0f, 1.0f),
                parseBool(props.getProperty("dropShadow"), true),
                parseBool(props.getProperty("vrcPillStyle"), true),
                parseBool(props.getProperty("vrcVoiceIcon"), true),
                clampFloat(props.getProperty("voiceIconOffsetX"), 7.2f, -4.0f, 18.0f),
                clampFloat(props.getProperty("pillOffsetY"), 0.0f, -8.0f, 8.0f),
                parseBool(props.getProperty("showInMenu"), true),
                parseBool(props.getProperty("showSelfNameTag"), true),
                UiTheme.fromKey(props.getProperty("uiTheme")),
                TextColorPreset.fromKey(props.getProperty("textColor")),
                clampFloat(props.getProperty("plateOpacity"), 1.0f, 0.30f, 1.00f));
        currentSnapshot = parsed;
        applySnapshotToFields(parsed);
        lastModifiedMs = Files.getLastModifiedTime(path).toMillis();
        lastCheckNs.set(System.nanoTime());
    }

    private static boolean parseBool(String raw, boolean fallback) {
        return raw == null ? fallback : Boolean.parseBoolean(raw.trim());
    }

    private static float clampFloat(String raw, float fallback, float min, float max) {
        if (raw == null || raw.isBlank()) return fallback;
        try {
            float v = Float.parseFloat(raw.trim());
            return Float.isFinite(v) ? Math.max(min, Math.min(max, v)) : fallback;
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }
}
