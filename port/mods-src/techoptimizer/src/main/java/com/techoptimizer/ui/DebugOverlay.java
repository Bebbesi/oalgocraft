package com.techoptimizer.ui;

import com.techoptimizer.TechOptimizerCore;
import com.techoptimizer.api.IHudOverlay;
import com.techoptimizer.api.PerformanceSnapshot;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.perf.PerformanceMonitor;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.gui.HudLayer;

/**
 * Client-side HUD debug overlay using NeoForge 26.4 {@link RegisterHudLayersEvent}, {@link HudLayer},
 * and {@link GuiGraphicsExtractor}. Strictly Vulkan-safe (no direct OpenGL calls).
 */
public final class DebugOverlay implements IHudOverlay {
    public static final Identifier LAYER_ID =
        Identifier.fromNamespaceAndPath(TechOptimizerCore.MOD_ID, "debug_overlay");

    private static final int PADDING_X = 6;
    private static final int PADDING_Y = 6;
    private static final int LINE_HEIGHT = 10;
    private static final int PANEL_X = 8;
    private static final int PANEL_Y = 8;
    private static final int PANEL_WIDTH = 228;
    private static final int BG_COLOR = 0xAA10141C;
    private static final int BORDER_COLOR = 0xCC3B82F6;
    private static final int TITLE_COLOR = 0xFF60A5FA;
    private static final int TEXT_COLOR = 0xFFE5E7EB;
    private static final int ACCENT_GREEN = 0xFF34D399;
    private static final int ACCENT_AMBER = 0xFFFBBF24;

    private final ConfigManager configManager;
    private final PerformanceMonitor performanceMonitor;
    private PerformanceMonitor.DetailedMetrics lastMetrics;
    private String[] cachedLines;
    private int cachedPanelWidth;

    public DebugOverlay(ConfigManager configManager, PerformanceMonitor performanceMonitor) {
        this.configManager = configManager;
        this.performanceMonitor = performanceMonitor;
    }

    public void onRegisterHudLayers(RegisterHudLayersEvent event) {
        event.registerAboveAll(LAYER_ID, this::render);
    }

    @Override
    public boolean isVisible() {
        return configManager.isDebugMode();
    }

    @Override
    public void setVisible(boolean visible) {
        configManager.setDebugMode(visible);
    }

    @Override
    public void toggleVisible() {
        configManager.setDebugMode(!configManager.isDebugMode());
    }

    private void render(GuiGraphicsExtractor gui) {
        if (!isVisible()) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();

        Font font = mc.font;
        PerformanceMonitor.DetailedMetrics metrics = performanceMonitor.getDetailedMetrics();
        PerformanceSnapshot snap = metrics.snapshot();

        String[] lines;
        int panelWidth;
        if (metrics == lastMetrics && cachedLines != null) {
            lines = cachedLines;
            panelWidth = cachedPanelWidth;
        } else {
            lines = buildLines(metrics, snap);
            panelWidth = PANEL_WIDTH;
            for (String line : lines) {
                panelWidth = Math.max(panelWidth, font.width(line) + (PADDING_X * 2));
            }
            lastMetrics = metrics;
            cachedLines = lines;
            cachedPanelWidth = panelWidth;
        }
        int panelHeight = (PADDING_Y * 2) + (lines.length * LINE_HEIGHT);
        int x0 = PANEL_X;
        int y0 = PANEL_Y;
        int x1 = x0 + panelWidth;
        int y1 = y0 + panelHeight;

        gui.fill(x0, y0, x1, y1, BG_COLOR);
        gui.fill(x0, y0, x1, y0 + 1, BORDER_COLOR);
        gui.fill(x0, y1 - 1, x1, y1, BORDER_COLOR);
        gui.fill(x0, y0, x0 + 1, y1, BORDER_COLOR);
        gui.fill(x1 - 1, y0, x1, y1, BORDER_COLOR);

        int textX = x0 + PADDING_X;
        int textY = y0 + PADDING_Y;
        for (int i = 0; i < lines.length; i++) {
            int color = switch (i) {
                case 0 -> TITLE_COLOR;
                case 1, 7 -> ACCENT_GREEN;
                case 5, 6 -> ACCENT_AMBER;
                default -> TEXT_COLOR;
            };
            gui.text(font, lines[i], textX, textY + (i * LINE_HEIGHT), color, true);
        }
    }

    public static String[] buildLines(
        PerformanceMonitor.DetailedMetrics metrics,
        PerformanceSnapshot snap
    ) {
        StringBuilder frameLine = new StringBuilder(32);
        frameLine.append("Frame: ");
        appendFixed(frameLine, snap.averageFrameTimeMs(), 2);
        frameLine.append(" ms (");
        appendFixed(frameLine, snap.estimatedFps(), 0);
        frameLine.append(" FPS)");

        StringBuilder savedLine = new StringBuilder(36);
        savedLine.append("Est. Saved: ");
        appendFixed(savedLine, metrics.estimatedSavedTimeUs(), 1);
        savedLine.append(" us (");
        appendFixed(savedLine, metrics.estimatedSavedTimeMs(), 3);
        savedLine.append(" ms)");

        return new String[] {
            "TechOptimizer [" + snap.activePreset().name() + "]",
            frameLine.toString(),
            "Machines: " + snap.totalTrackedMachines() + " det | " + snap.renderedMachines() + " rnd | " + snap.culledMachines() + " cull",
            "LOD0:" + metrics.lod0Count() + " LOD1:" + metrics.lod1Count() + " LOD2:" + metrics.lod2Count() + " LOD3:" + metrics.lod3Count(),
            "Suspended: " + metrics.suspendedCount() + " | Active Anim: " + snap.activeAnimations(),
            "Saved Updates: " + metrics.frameVisualUpdatesSaved() + " (total " + metrics.totalVisualUpdatesSaved() + ")",
            "Anim Susp: " + metrics.frameAnimationsSuspended() + " | Particles Avoided: " + snap.particlesSuppressed(),
            savedLine.toString()
        };
    }

    private static void appendFixed(StringBuilder sb, double value, int decimals) {
        if (!Double.isFinite(value)) {
            sb.append('0');
            if (decimals > 0) {
                sb.append('.');
                for (int i = 0; i < decimals; i++) {
                    sb.append('0');
                }
            }
            return;
        }
        long scale = switch (decimals) {
            case 0 -> 1L;
            case 1 -> 10L;
            case 2 -> 100L;
            case 3 -> 1000L;
            default -> {
                long s = 1L;
                for (int i = 0; i < decimals; i++) {
                    s *= 10L;
                }
                yield s;
            }
        };
        double scaledDouble = value * scale;
        long scaled = scaledDouble >= 9_000_000_000_000_000_000.0
            ? 9_000_000_000_000_000_000L
            : (scaledDouble <= -9_000_000_000_000_000_000.0
                ? -9_000_000_000_000_000_000L
                : Math.round(scaledDouble));
        if (scaled < 0L) {
            sb.append('-');
            scaled = -scaled;
        }
        if (decimals == 0) {
            sb.append(scaled);
            return;
        }
        long whole = scaled / scale;
        long frac = scaled % scale;
        sb.append(whole).append('.');
        for (long div = scale / 10L; div >= 10L && frac < div; div /= 10L) {
            sb.append('0');
        }
        sb.append(frac);
    }
}
