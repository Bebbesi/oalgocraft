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

        String[] lines = buildLines(metrics, snap);
        int panelWidth = PANEL_WIDTH;
        for (String line : lines) {
            panelWidth = Math.max(panelWidth, font.width(line) + (PADDING_X * 2));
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

    private static String[] buildLines(
        PerformanceMonitor.DetailedMetrics metrics,
        PerformanceSnapshot snap
    ) {
        return new String[] {
            "TechOptimizer [" + snap.activePreset().name() + "]",
            String.format(
                "Frame: %.2f ms (%.0f FPS)",
                snap.averageFrameTimeMs(),
                snap.estimatedFps()
            ),
            String.format(
                "Machines: %d det | %d rnd | %d cull",
                snap.totalTrackedMachines(),
                snap.renderedMachines(),
                snap.culledMachines()
            ),
            String.format(
                "LOD0:%d LOD1:%d LOD2:%d LOD3:%d",
                metrics.lod0Count(),
                metrics.lod1Count(),
                metrics.lod2Count(),
                metrics.lod3Count()
            ),
            String.format(
                "Suspended: %d | Active Anim: %d",
                metrics.suspendedCount(),
                snap.activeAnimations()
            ),
            String.format(
                "Saved Updates: %d (total %d)",
                metrics.frameVisualUpdatesSaved(),
                metrics.totalVisualUpdatesSaved()
            ),
            String.format(
                "Anim Susp: %d | Particles Avoided: %d",
                metrics.frameAnimationsSuspended(),
                snap.particlesSuppressed()
            ),
            String.format(
                "Est. Saved: %.1f us (%.3f ms)",
                metrics.estimatedSavedTimeUs(),
                metrics.estimatedSavedTimeMs()
            )
        };
    }
}
