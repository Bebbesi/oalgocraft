package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientPovStreamer.PovStreamStatus;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.ToIntFunction;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;

/**
 * Lightweight, OFF-by-default toggleable HUD status badge showing when an AI companion's live POV
 * capture stream is active along with its active engine, resolution, and capture latency.
 *
 * <p>Strictly client-only, zero GPU texture uploads, zero flicker, zero HUD clutter when off
 * or idle, and zero steady-state GC allocations per render frame via immutable-status layout
 * caching and precomputed label tables. Auto-hides when F1 hides the HUD or when the F3 debug
 * overlay is open.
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
    private static final int COLOR_HIGHLIGHT = 0x1AFFFFFF;
    private static final int COLOR_BORDER = 0x66405478;
    private static final int COLOR_ACCENT_LIVE = 0xFF22D3EE;
    private static final int COLOR_ACCENT_CAPTURE = 0xFFF59E0B;
    private static final int COLOR_ACCENT_RECENT = 0xFF22C55E;
    private static final int COLOR_TITLE = 0xFFF1F5F9;
    private static final int COLOR_META = 0xFF94A3B8;
    private static final int COLOR_TELEMETRY = 0xFFCBD5E1;

    private static final String PREFIX_LIVE = "\u25CF POV LIVE";
    private static final String PREFIX_POV = "\u25CF POV";
    private static final String ELLIPSIS = "...";
    private static final String ENGINE_B_LABEL = "Engine B";
    private static final String ENGINE_A_LABEL = "Engine A";
    private static final String ENGINE_C_LABEL = "Engine C";
    private static final String ENGINE_SERVER_ID = "server_dda_rgb";

    private static final String[] FPS_LABELS = buildFpsLabels();
    private static final String[] AGE_SEC_LABELS = buildAgeSecLabels();

    private static final AtomicBoolean ENABLED = new AtomicBoolean(false);
    private static final HudLayoutCache RENDER_CACHE = new HudLayoutCache();

    private CompanionPovHudPreview() {
    }

    private static String[] buildFpsLabels() {
        String[] labels = new String[21];
        for (int i = 0; i < labels.length; i++) {
            labels[i] = (i / 10) + "." + (i % 10) + " FPS";
        }
        return labels;
    }

    private static String[] buildAgeSecLabels() {
        String[] labels = new String[16];
        for (int i = 0; i < labels.length; i++) {
            labels[i] = i + "s ago";
        }
        return labels;
    }

    /** Returns {@code true} when the optional POV mini-HUD badge is enabled (OFF by default). */
    public static boolean isEnabled() {
        return ENABLED.get();
    }

    /** Explicitly enables or disables the optional POV mini-HUD badge. */
    public static void setEnabled(boolean enabled) {
        ENABLED.set(enabled);
        if (!enabled) {
            RENDER_CACHE.reset();
        }
    }

    /** Atomically toggles the optional POV mini-HUD badge and returns the new state. */
    public static boolean toggleEnabled() {
        while (true) {
            boolean cur = ENABLED.get();
            boolean next = !cur;
            if (ENABLED.compareAndSet(cur, next)) {
                if (!next) {
                    RENDER_CACHE.reset();
                }
                return next;
            }
        }
    }

    /** Resets the toggle back to its OFF-by-default state and clears cached layout references. */
    public static void resetState() {
        ENABLED.set(false);
        RENDER_CACHE.reset();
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

        HudLayoutCache cache = RENDER_CACHE;
        int screenW = gui.guiWidth();
        long ageSecBucket = computeAgeSecBucket(status, nowMs);
        if (cache.status != status
                || cache.ageSecBucket != ageSecBucket
                || cache.fontRef != font
                || cache.screenW != screenW) {
            recomputeLayout(cache, status, nowMs, ageSecBucket, font, screenW, font::width);
        }

        int x = cache.badgeX;
        int y = cache.badgeY;
        int badgeW = cache.badgeW;

        gui.fill(x, y, x + badgeW, y + BADGE_HEIGHT, COLOR_BG);
        gui.fill(x + 3, y + 1, x + badgeW - 1, y + 2, COLOR_HIGHLIGHT);
        gui.fill(x, y, x + 3, y + BADGE_HEIGHT, cache.accentColor);
        gui.outline(x, y, badgeW, BADGE_HEIGHT, COLOR_BORDER);

        gui.text(font, cache.headerTruncated, x + 7, y + 4, COLOR_TITLE, true);
        if (cache.hasRightMeta) {
            gui.text(font, cache.rightMeta, cache.rightX, y + 4, cache.rightColor, true);
        }
        gui.text(font, cache.telemetryTruncated, x + 7, y + 15, COLOR_TELEMETRY, false);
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

    /** Pure-Java human-readable short label for the active POV engine identifier (zero-GC on standard engines). */
    public static String formatEngineLabel(String engine) {
        if (engine == null || engine.isEmpty()) {
            return "POV";
        }
        if (AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH.equals(engine)) {
            return ENGINE_B_LABEL;
        }
        if (AzyOffscreenGpuPovRenderer.ENGINE_GPU_OFFSCREEN.equals(engine)) {
            return ENGINE_A_LABEL;
        }
        if (ENGINE_SERVER_ID.equals(engine)) {
            return ENGINE_C_LABEL;
        }
        String trimmed = engine.trim();
        if (trimmed.isEmpty()) {
            return "POV";
        }
        String norm = trimmed.toLowerCase(Locale.ROOT);
        if (AzyOffscreenGpuPovRenderer.ENGINE_CLIENT_TEXTURED_RAYMARCH.equals(norm)) {
            return ENGINE_B_LABEL;
        }
        if (AzyOffscreenGpuPovRenderer.ENGINE_GPU_OFFSCREEN.equals(norm)) {
            return ENGINE_A_LABEL;
        }
        if (ENGINE_SERVER_ID.equals(norm)) {
            return ENGINE_C_LABEL;
        }
        return norm.length() > 16 ? norm.substring(0, 16) : norm;
    }

    /** Pure-Java header text showing live/active POV state and companion name. */
    public static String formatHeaderLabel(PovStreamStatus status) {
        if (status == null) {
            return PREFIX_POV;
        }
        String prefix = status.streamingActive() ? PREFIX_LIVE : PREFIX_POV;
        String rawName = status.companionName();
        if (rawName == null || rawName.isEmpty()) {
            return prefix;
        }
        String name = hasEdgeWhitespace(rawName) ? rawName.trim() : rawName;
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
            float fps = status.targetFps();
            int tenths = Math.round(fps * 10.0f);
            if (tenths >= 0 && tenths < FPS_LABELS.length) {
                return FPS_LABELS[tenths];
            }
            return String.format(Locale.ROOT, "%.1f FPS", fps);
        }
        if (status.hasFrame()) {
            long ageSec = Math.max(0L, (nowMs - status.lastCaptureEpochMs()) / 1000L);
            if (ageSec < AGE_SEC_LABELS.length) {
                return AGE_SEC_LABELS[(int) ageSec];
            }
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
        String engineLabel = formatEngineLabel(status.engine());
        StringBuilder sb = new StringBuilder(engineLabel.length() + 20);
        sb.append(engineLabel)
                .append(" \u2022 ")
                .append(status.width())
                .append('x')
                .append(status.height())
                .append(" \u2022 ")
                .append(status.captureMs())
                .append("ms");
        return sb.toString();
    }

    static long computeAgeSecBucket(PovStreamStatus status, long nowMs) {
        if (status == null || status.streamingActive() || !status.hasFrame()) {
            return -1L;
        }
        return Math.max(0L, (nowMs - status.lastCaptureEpochMs()) / 1000L);
    }

    /**
     * Pure-Java steady-state layout cache update used by {@link #render(GuiGraphicsExtractor)} and
     * unit tests to verify zero steady-state allocations.
     *
     * @return {@code true} if the layout was recomputed (cache miss), {@code false} on zero-GC cache hit
     */
    static boolean updateLayoutCache(
            HudLayoutCache cache,
            PovStreamStatus status,
            long nowMs,
            Object fontIdentity,
            int screenW,
            ToIntFunction<String> widthMeasurer
    ) {
        long ageSecBucket = computeAgeSecBucket(status, nowMs);
        if (cache.status == status
                && cache.ageSecBucket == ageSecBucket
                && cache.fontRef == fontIdentity
                && cache.screenW == screenW) {
            return false;
        }
        recomputeLayout(cache, status, nowMs, ageSecBucket, fontIdentity, screenW, widthMeasurer);
        return true;
    }

    private static void recomputeLayout(
            HudLayoutCache cache,
            PovStreamStatus status,
            long nowMs,
            long ageSecBucket,
            Object fontIdentity,
            int screenW,
            ToIntFunction<String> widthMeasurer
    ) {
        String header = formatHeaderLabel(status);
        String rightMeta = formatRightMeta(status, nowMs);
        String telemetry = formatTelemetryLine(status);

        boolean hasRight = !rightMeta.isEmpty();
        int rightWidth = hasRight ? widthMeasurer.applyAsInt(rightMeta) : 0;
        int headerWidth = widthMeasurer.applyAsInt(header) + (hasRight ? rightWidth + 10 : 0);
        int telemetryWidth = widthMeasurer.applyAsInt(telemetry);
        int badgeW = Math.max(MIN_BADGE_WIDTH, Math.min(MAX_BADGE_WIDTH, Math.max(headerWidth, telemetryWidth) + 14));

        int x = Math.max(MARGIN_X, screenW - badgeW - MARGIN_X);
        int y = MARGIN_Y;
        int maxHeaderWidth = Math.max(24, badgeW - 14 - (hasRight ? rightWidth + 6 : 0));

        cache.status = status;
        cache.ageSecBucket = ageSecBucket;
        cache.fontRef = fontIdentity;
        cache.screenW = screenW;
        cache.badgeX = x;
        cache.badgeY = y;
        cache.badgeW = badgeW;
        cache.rightX = x + badgeW - rightWidth - 5;
        cache.hasRightMeta = hasRight;
        cache.rightMeta = rightMeta;
        cache.rightColor = status.streamingActive() ? COLOR_ACCENT_LIVE : COLOR_META;
        cache.accentColor = status.captureInFlight()
                ? COLOR_ACCENT_CAPTURE
                : (status.streamingActive() ? COLOR_ACCENT_LIVE : COLOR_ACCENT_RECENT);
        cache.headerTruncated = truncateWithMeasurer(header, maxHeaderWidth, widthMeasurer);
        cache.telemetryTruncated = truncateWithMeasurer(telemetry, badgeW - 12, widthMeasurer);
    }

    /**
     * O(log N) binary-search text truncation replacing the previous O(N^2) per-char concatenation loop.
     */
    static String truncateWithMeasurer(String text, int maxWidth, ToIntFunction<String> widthMeasurer) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (widthMeasurer.applyAsInt(text) <= maxWidth) {
            return text;
        }
        int target = Math.max(0, maxWidth - widthMeasurer.applyAsInt(ELLIPSIS));
        if (target <= 0) {
            return ELLIPSIS;
        }
        int lo = 0;
        int hi = text.length();
        while (lo < hi) {
            int mid = (lo + hi + 1) >>> 1;
            if (widthMeasurer.applyAsInt(text.substring(0, mid)) <= target) {
                lo = mid;
            } else {
                hi = mid - 1;
            }
        }
        return lo == 0 ? ELLIPSIS : text.substring(0, lo) + ELLIPSIS;
    }

    private static boolean hasEdgeWhitespace(String s) {
        int len = s.length();
        return len > 0 && (s.charAt(0) <= ' ' || s.charAt(len - 1) <= ' ');
    }

    static final class HudLayoutCache {
        PovStreamStatus status;
        long ageSecBucket = Long.MIN_VALUE;
        Object fontRef;
        int screenW = -1;
        String headerTruncated = "";
        String rightMeta = "";
        String telemetryTruncated = "";
        int badgeX;
        int badgeY;
        int badgeW;
        int rightX;
        int rightColor;
        int accentColor;
        boolean hasRightMeta;

        void reset() {
            status = null;
            ageSecBucket = Long.MIN_VALUE;
            fontRef = null;
            screenW = -1;
            headerTruncated = "";
            rightMeta = "";
            telemetryTruncated = "";
            hasRightMeta = false;
        }
    }
}
