package com.oalgocraft.client.crafting;

import com.oalgocraft.client.ui.UiRect;
import java.util.ArrayList;
import java.util.List;

/**
 * Pure-Java placement, hit-testing, and tooltip formatting for the compact
 * {@code < 1/N >} crafting recipe conflict cycler widget.
 */
public final class CraftingConflictLayout {
    public static final int ARROW_WIDTH = 8;
    public static final int MIN_LABEL_WIDTH = 18;
    public static final int WIDGET_HEIGHT = 12;
    public static final int SCREEN_MARGIN = 2;

    /** Standard clearance above/below a 16x16 crafting ResultSlot. */
    public static final int RESULT_GAP_SMALL = 4;
    public static final int RESULT_GAP_BIG = 6;

    public static final String TOOLTIP_HINT_LINE = "Click o rotellina per cambiare output";

    private CraftingConflictLayout() {}

    public record CyclerPlacement(
            UiRect widgetRect,
            UiRect prevButtonRect,
            UiRect nextButtonRect,
            UiRect labelRect,
            String placementTag) {

        public int deltaForClick(double mouseX, double mouseY, boolean rightClick) {
            if (!this.widgetRect.contains(mouseX, mouseY)) {
                return 0;
            }
            if (rightClick || this.prevButtonRect.contains(mouseX, mouseY)) {
                return -1;
            }
            return 1;
        }

        public int deltaForScroll(double mouseX, double mouseY, double scrollY) {
            if (!this.widgetRect.contains(mouseX, mouseY) || scrollY == 0.0) {
                return 0;
            }
            return scrollY > 0.0 ? -1 : 1;
        }
    }

    public static String formatCounter(int selectedIndex, int totalCount) {
        int safeTotal = Math.max(1, totalCount);
        int clampedIndex = Math.max(0, Math.min(selectedIndex, safeTotal - 1));
        return (clampedIndex + 1) + "/" + safeTotal;
    }

    /**
     * Computes the compact pixel width of {@code < 1/N >} for a given measured counter width.
     */
    public static int computeWidgetWidth(int counterTextWidth) {
        int labelWidth = Math.max(MIN_LABEL_WIDTH, counterTextWidth + 4);
        return ARROW_WIDTH + labelWidth + ARROW_WIDTH;
    }

    /**
     * Builds the bilingual tooltip lines requested for the cycler widget.
     */
    public static List<String> formatTooltipLines(
            int selectedIndex, int totalCount, String outputLabel, String modName) {
        String counter = formatCounter(selectedIndex, totalCount);
        String label = (outputLabel == null || outputLabel.isBlank()) ? "Output" : outputLabel.trim();
        String modSuffix = (modName == null || modName.isBlank()) ? "" : " (" + modName.trim() + ")";
        String header = "Ricetta " + counter + ": " + label + modSuffix;
        return List.of(header, TOOLTIP_HINT_LINE);
    }

    /**
     * Finds the cleanest non-overlapping position for the {@code < 1/N >} cycler anchored
     * to the screen's crafting {@code ResultSlot}.
     *
     * @param resultSlot      absolute 16x16 bounding box of the crafting {@code ResultSlot}
     * @param panelRect       absolute bounding box of the container screen panel
     * @param screenWidth     scaled GUI screen width
     * @param screenHeight    scaled GUI screen height
     * @param widgetWidth     computed width of the cycler pill
     * @param slotBoxes       all active container slot boxes (including {@code resultSlot})
     * @param obstacleWidgets all visible active widget boxes already on the screen
     */
    public static CyclerPlacement placeCycler(
            UiRect resultSlot,
            UiRect panelRect,
            int screenWidth,
            int screenHeight,
            int widgetWidth,
            List<UiRect> slotBoxes,
            List<UiRect> obstacleWidgets) {
        int w = Math.max(ARROW_WIDTH * 2 + MIN_LABEL_WIDTH, widgetWidth);
        int h = WIDGET_HEIGHT;
        int minX = SCREEN_MARGIN;
        int minY = SCREEN_MARGIN;
        int maxX = Math.max(minX + w, screenWidth - SCREEN_MARGIN);
        int maxY = Math.max(minY + h, screenHeight - SCREEN_MARGIN);

        List<UiRect> slots = slotBoxes != null ? slotBoxes : List.of();
        List<UiRect> widgets = obstacleWidgets != null ? obstacleWidgets : List.of();

        int rx = resultSlot.x();
        int ry = resultSlot.y();
        int rcx = resultSlot.centerX();
        int centeredX = clamp(rcx - w / 2, minX, maxX - w);
        int panelRightAlignedX = clamp(panelRect.right() - w - 2, minX, maxX - w);
        int panelRightFlushX = clamp(panelRect.right() - w, minX, maxX - w);
        int rightAlignedX = clamp(resultSlot.right() - w, minX, maxX - w);
        int leftAlignedX = clamp(rx, minX, maxX - w);
        int sideRightX = clamp(resultSlot.right() + RESULT_GAP_BIG, minX, maxX - w);
        int outsideRightX = clamp(Math.max(resultSlot.right() + RESULT_GAP_BIG, panelRect.right() + 4), minX, maxX - w);
        int sideY = clamp(resultSlot.centerY() - h / 2, minY, maxY - h);

        record Candidate(int x, int y, String tag) {}
        List<Candidate> candidates = new ArrayList<>();
        boolean resultInsidePanel = resultSlot.x() >= panelRect.x() && resultSlot.right() <= panelRect.right();
        boolean centeredFitsInPanel = centeredX >= panelRect.x() + 2 && centeredX + w <= panelRect.right() - 2;
        if (resultInsidePanel && !centeredFitsInPanel) {
            // InventoryScreen & CuriosScreen (2x2 ResultSlot at 154,28):
            // 1. Directly below ResultSlot (140,48 / 136,48) when clear (CuriosScreen / no IPN).
            // 2. Centered under the 2x2 crafting area (112,56) when IPN's Continuous Crafting [check]
            //    occupies (135,43..54) and RecipeBookToggleButton is hidden (FastBench default).
            // 3. Above the panel's top-right edge (136,-14) when both IPN [check] and RecipeBook
            //    are visible, avoiding localized "Fabbricazione" header at (97,6..18).
            // 4. Directly above ResultSlot (140,12) as final in-panel fallback.
            int belowCraftMidX = clamp(rx - w - RESULT_GAP_SMALL, minX, maxX - w);
            candidates.add(new Candidate(panelRightAlignedX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_panel_right"));
            candidates.add(new Candidate(panelRightFlushX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_panel_flush_right"));
            candidates.add(new Candidate(belowCraftMidX, resultSlot.bottom() + 12, "below_craft_mid"));
            candidates.add(new Candidate(panelRightAlignedX, panelRect.y() - h - 2, "above_panel_right_edge"));
            candidates.add(new Candidate(panelRightAlignedX, ry - h - RESULT_GAP_SMALL, "above_panel_right"));
            candidates.add(new Candidate(panelRightFlushX, ry - h - RESULT_GAP_SMALL, "above_panel_flush_right"));
        } else if (resultInsidePanel) {
            // CraftingScreen / Tinkers CraftingStation (3x3 ResultSlot at 124,35):
            // (leftPos + 115, topPos + 55, 34, 12), fallback above (115, 19).
            candidates.add(new Candidate(centeredX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_center"));
            candidates.add(new Candidate(centeredX, ry - h - RESULT_GAP_SMALL, "above_center"));
        }
        candidates.add(new Candidate(centeredX, ry - h - RESULT_GAP_BIG, "above_center_big"));
        candidates.add(new Candidate(centeredX, ry - h - RESULT_GAP_SMALL, "above_center"));
        candidates.add(new Candidate(centeredX, resultSlot.bottom() + RESULT_GAP_BIG, "below_center_big"));
        candidates.add(new Candidate(centeredX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_center"));
        if (resultInsidePanel) {
            candidates.add(new Candidate(panelRightAlignedX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_panel_right"));
            candidates.add(new Candidate(panelRightFlushX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_panel_flush_right"));
            candidates.add(new Candidate(panelRightAlignedX, ry - h - RESULT_GAP_SMALL, "above_panel_right"));
            candidates.add(new Candidate(panelRightFlushX, ry - h - RESULT_GAP_SMALL, "above_panel_flush_right"));
        }
        candidates.add(new Candidate(rightAlignedX, ry - h - RESULT_GAP_SMALL, "above_right"));
        candidates.add(new Candidate(leftAlignedX, ry - h - RESULT_GAP_SMALL, "above_left"));
        candidates.add(new Candidate(rightAlignedX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_right"));
        candidates.add(new Candidate(leftAlignedX, resultSlot.bottom() + RESULT_GAP_SMALL, "below_left"));
        candidates.add(new Candidate(sideRightX, sideY, "beside_right"));
        candidates.add(new Candidate(outsideRightX, sideY, "outside_right"));
        candidates.add(new Candidate(centeredX, panelRect.y() - h - RESULT_GAP_SMALL, "above_panel"));
        candidates.add(new Candidate(centeredX, panelRect.bottom() + RESULT_GAP_SMALL, "below_panel"));

        // First try strict clearance (1px padding around slots & widgets).
        for (Candidate c : candidates) {
            UiRect rect = new UiRect(c.x(), c.y(), w, h);
            if (isClear(rect, slots, widgets, minX, minY, maxX, maxY, 1, 1)) {
                return buildPlacement(rect, c.tag());
            }
        }
        // Next try exact non-overlap (0px padding).
        for (Candidate c : candidates) {
            UiRect rect = new UiRect(c.x(), c.y(), w, h);
            if (isClear(rect, slots, widgets, minX, minY, maxX, maxY, 0, 0)) {
                return buildPlacement(rect, c.tag());
            }
        }

        // Deterministic spiral fallback around above-result position.
        int anchorX = centeredX;
        int anchorY = clamp(ry - h - RESULT_GAP_SMALL, minY, maxY - h);
        UiRect best = null;
        long bestDistSq = Long.MAX_VALUE;
        for (int y = minY; y <= maxY - h; y += 2) {
            for (int x = minX; x <= maxX - w; x += 2) {
                UiRect rect = new UiRect(x, y, w, h);
                long distSq = rect.distanceSquaredTo(anchorX, anchorY);
                if (distSq >= bestDistSq) {
                    continue;
                }
                if (isClear(rect, slots, widgets, minX, minY, maxX, maxY, 0, 0)) {
                    best = rect;
                    bestDistSq = distSq;
                }
            }
        }
        if (best != null) {
            return buildPlacement(best, "fallback_spiral");
        }

        // Absolute last resort if the entire screen is filled.
        return buildPlacement(new UiRect(anchorX, anchorY, w, h), "fallback_clamped");
    }

    private static CyclerPlacement buildPlacement(UiRect rect, String tag) {
        int labelWidth = rect.width() - ARROW_WIDTH * 2;
        UiRect prev = new UiRect(rect.x(), rect.y(), ARROW_WIDTH, rect.height());
        UiRect label = new UiRect(rect.x() + ARROW_WIDTH, rect.y(), labelWidth, rect.height());
        UiRect next = new UiRect(rect.x() + ARROW_WIDTH + labelWidth, rect.y(), ARROW_WIDTH, rect.height());
        return new CyclerPlacement(rect, prev, next, label, tag);
    }

    private static boolean isClear(
            UiRect candidate,
            List<UiRect> slots,
            List<UiRect> widgets,
            int minX,
            int minY,
            int maxX,
            int maxY,
            int slotPad,
            int widgetPad) {
        if (!candidate.isWithin(minX, minY, maxX, maxY)) {
            return false;
        }
        for (UiRect slot : slots) {
            if (candidate.intersectsWithPadding(slot, slotPad)) {
                return false;
            }
        }
        for (UiRect widget : widgets) {
            if (candidate.intersectsWithPadding(widget, widgetPad)) {
                return false;
            }
        }
        return true;
    }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(value, max));
    }
}
