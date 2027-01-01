package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientPovStreamer.PovStreamStatus;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;

/**
 * Lightweight, OFF-by-default toggleable HUD status badge showing when an AI companion's live POV
 * capture stream is active along with its active engine, resolution, and capture latency.
 *
 * <p>Strictly client-only, zero GPU texture uploads, zero flicker, and zero HUD clutter when off
 * or idle. Auto-hides when F1 hides the HUD or when the F3 debug overlay is open.
 */
public final class CompanionPovHudPreview {
    public static final Identifier LAYER_ID =
            Identifier.fromNamespaceAndPath("oalgomind", "companion_pov_hud");

    /** Keep the badge briefly visible after a one-shot POV capture so the user can inspect engine/ms. */
    public static final long RECENT_CAPTURE_DISPLAY_MS = 8_000L;

    private static final int MIN_BADGE_WIDTH = 136;
    private static final int MAX_BADGE_WIDTH = 220;
    private static final int BADGE_HEIGHT = 27;
    private static final int MARGIN_X = 8;
    private static final int MARGIN_Y = 8;

    private static final int COLOR_BG = 0xCC0E1422;
    private static final int COLOR_BORDER = 0x66405478;
    private static final int COLOR_ACCENT_LIVE = 0xFF22D3EE;
    private static final int COLOR_ACCENT_CAPTURE = 0xFFF59E0B;
    private static final int COLOR_ACCENT_RECENT = 0xFF22C55E;
    private static final int COLOR_TITLE = 0xFFF1F5F9;
    private static final int COLOR_META = 0xFF94A3B8;
    private static final int COLOR_TELEMETRY = 0xFFCBD5E1;

    private static final AtomicBoolean ENABLED = new AtomicBoolean(false);

    private CompanionPovHudPreview() {
    }

    /** Returns {@code true} when the optional POV mini-HUD badge is enabled (OFF by default). */
    public static boolean isEnabled() {
        return ENABLED.get();
    }

    /** Explicitly enables or disables the optional POV mini-HUD badge. */
    public static void setEnabled(boolean enabled) {
        ENABLED.set(enabled);
    }

    /** Atomically toggles the optional POV mini-HUD badge and returns the new state. */
    public static boolean toggleEnabled() {
        while (true) {
            boolean cur = ENABLED.get();
            if (ENABLED.compareAndSet(cur, !cur)) {
                return !cur;
            }
        }
    }

    /** Resets the toggle back to its OFF-by-default state. */
    public static void resetState() {
        ENABLED.set(false);
    }

    public static void register(RegisterHudLayersEvent event) {
        if (event != null) {
            event.registerAboveAll(LAYER_ID, CompanionPovHudPreview::render);
        }
    }

    public static void render(GuiGraphicsExtractor gui) {
        if (!ENABLED.get() || gui == null) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || mc.level == null) {
            return;
        }
        if (mc.gui != null && mc.gui.hud != null && mc.gui.hud.isHidden()) {
            return;
        }
        if (mc.getDebugOverlay() != null && mc.getDebugOverlay().showDebugScreen()) {
            return;
        }

        PovStreamStatus status = CompanionClientPovStreamer.getStreamStatus();
        long nowMs = System.currentTimeMillis();
        if (!shouldDisplayBadge(status, nowMs)) {
            return;
        }

        Font font = mc.font;
        if (font == null) {
            return;
        }

        String header = formatHeaderLabel(status);
        String rightMeta = formatRightMeta(status, nowMs);
        String telemetry = formatTelemetryLine(status);

        int headerWidth = font.width(header) + (rightMeta.isEmpty() ? 0 : font.width(rightMeta) + 10);
        int telemetryWidth = font.width(telemetry);
        int badgeW = Math.max(MIN_BADGE_WIDTH, Math.min(MAX_BADGE_WIDTH, Math.max(headerWidth, telemetryWidth) + 14));

        int screenW = gui.guiWidth();
        int x = Math.max(MARGIN_X, screenW - badgeW - MARGIN_X);
        int y = MARGIN_Y;

        int accent = status.captureInFlight()
                ? COLOR_ACCENT_CAPTURE
                : (status.streamingActive() ? COLOR_ACCENT_LIVE : COLOR_ACCENT_RECENT);

        gui.fill(x, y, x + badgeW, y + BADGE_HEIGHT, COLOR_BG);
        gui.fill(x, y, x + 3, y + BADGE_HEIGHT, accent);
        gui.outline(x, y, badgeW, BADGE_HEIGHT, COLOR_BORDER);

        int rightWidth = rightMeta.isEmpty() ? 0 : font.width(rightMeta);
        int maxHeaderWidth = Math.max(24, badgeW - 14 - (rightWidth > 0 ? rightWidth + 6 : 0));
        gui.text(font, truncate(font, header, maxHeaderWidth), x + 7, y + 4, COLOR_TITLE, true);

        if (!rightMeta.isEmpty()) {
            int rightColor = status.streamingActive() ? COLOR_ACCENT_LIVE : COLOR_META;
            gui.text(font, rightMeta, x + badgeW - rightWidth - 5, y + 4, rightColor, true);
        }

        gui.text(font, truncate(font, telemetry, badgeW - 12), x + 7, y + 15, COLOR_TELEMETRY, false);
    }

    /**
     * Pure-Java visibility predicate: displays the badge only while continuous streaming is active,
     * a capture is currently in flight, or a frame completed within {@link #RECENT_CAPTURE_DISPLAY_MS}.
     */
    public static boolean shouldDisplayBadge(PovStreamStatus status, long nowMs) {
        if (status == null) {
            return false;
        }
        if (status.streamingActive() || status.captureInFlight()) {
            return true;
        }
        if (!status.hasFrame()) {
            return false;
        }
        long ageMs = nowMs - status.lastCaptureEpochMs();
        return ageMs >= 0L && ageMs <= RECENT_CAPTURE_DISPLAY_MS;
    }

    /** Pure-Java human-readable short label for the active POV engine identifier. */
    public static String formatEngineLabel(String engine) {
        if (engine == null || engine.isBlank()) {
            return "POV";
        }
        String norm = engine.trim().toLowerCase(Locale.ROOT);
        if (AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH.equals(norm)) {
            return "Engine B";
        }
        if (AzyOffscreenGpuPovRenderer.ENGINE_GPU_OFFSCREEN.equals(norm)) {
            return "Engine A";
        }
        if ("server_dda_rgb".equals(norm)) {
            return "Engine C";
        }
        return norm.length() > 16 ? norm.substring(0, 16) : norm;
    }

    /** Pure-Java header text showing live/active POV state and companion name. */
    public static String formatHeaderLabel(PovStreamStatus status) {
        if (status == null) {
            return "\u25CF POV";
        }
        String prefix = status.streamingActive() ? "\u25CF POV LIVE" : "\u25CF POV";
        String name = status.companionName() != null ? status.companionName().trim() : "";
        if (name.isEmpty()) {
            return prefix;
        }
        return prefix + " \u2022 " + name;
    }

    /** Pure-Java right-aligned metadata (target FPS when streaming, or frame age on one-shot capture). */
    public static String formatRightMeta(PovStreamStatus status, long nowMs) {
        if (status == null) {
            return "";
        }
        if (status.streamingActive() && status.targetFps() > 0.0f) {
            return String.format(Locale.ROOT, "%.1f FPS", status.targetFps());
        }
        if (status.hasFrame()) {
            long ageSec = Math.max(0L, (nowMs - status.lastCaptureEpochMs()) / 1000L);
            return ageSec + "s ago";
        }
        return "";
    }

    /** Pure-Java telemetry line formatting engine, resolution, and capture latency in milliseconds. */
    public static String formatTelemetryLine(PovStreamStatus status) {
        if (status == null || !status.hasFrame()) {
            if (status != null && (status.streamingActive() || status.captureInFlight())) {
                return "Capturing POV frame...";
            }
            return "Idle";
        }
        return formatEngineLabel(status.engine())
                + " \u2022 " + status.width() + "x" + status.height()
                + " \u2022 " + status.captureMs() + "ms";
    }

    private static String truncate(Font font, String text, int maxWidth) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (font.width(text) <= maxWidth) {
            return text;
        }
        String ell = "...";
        int target = Math.max(0, maxWidth - font.width(ell));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            if (font.width(sb.toString() + ch) > target) {
                break;
            }
            sb.append(ch);
        }
        return sb.append(ell).toString();
    }
}
