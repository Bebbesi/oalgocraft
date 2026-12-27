package com.oalgocraft.client.ui;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Pure-Java deterministic geometry solver that eliminates overlaps between small
 * mod buttons, interactive container {@code Slot} boxes, and forbidden HUD zones
 * (such as the top-left FTB Library sidebar).
 *
 * <p>Deliberately free of Minecraft runtime references so full simulated screen
 * layouts can be verified directly under JUnit 5.
 */
public final class ContainerUiLayoutSolver {
    /** Widgets at least this wide or tall are treated as structural panels, not movable buttons. */
    public static final int MAX_MOVABLE_SIZE = 60;

    /** Default breathing gap between a relocated button and neighboring widgets/panel edges. */
    public static final int RAIL_GAP = 4;

    /** Preferred gap between two adjacent buttons on a rail. */
    public static final int WIDGET_GAP = 2;

    /** Minimum inset from screen edges when relocating widgets. */
    public static final int SCREEN_MARGIN = 2;

    /** Default top-left FTB Library sidebar safe zone when FTB Library is loaded. */
    public static final UiRect FTB_SIDEBAR_SAFE_ZONE = new UiRect(0, 0, 82, 44);

    private static final List<String> EXCLUDED_CLASS_MARKERS = List.of(
            "slotgroup",
            "slotwidget",
            "trashslot",
            "slotlock",
            "lockslot",
            "lockindicator",
            "lockedslot",
            "recipebook",
            "fancymenu",
            "abstractsimiwidget",
            "net.createmod.catnip.",
            "com.simibubi.create.foundation.gui.widget.",
            "com.rae.creatingspace.",
            "com.george_vi.electroenergetics.",
            "com.aeronautics."
    );

    private ContainerUiLayoutSolver() {}

    public record ScreenBounds(
            int screenWidth,
            int screenHeight,
            int panelLeft,
            int panelTop,
            int panelWidth,
            int panelHeight) {
        public int panelRight() {
            return this.panelLeft + this.panelWidth;
        }

        public int panelBottom() {
            return this.panelTop + this.panelHeight;
        }
    }

    public record WidgetEntry(
            int id,
            UiRect rect,
            String className,
            boolean visible,
            boolean active,
            boolean isEditBox,
            boolean isRecipeBookButton,
            boolean isSlotContainerWidget,
            boolean isExplicitOverlay) {

        public boolean isEligibleObstacle() {
            return this.visible && this.active && !this.rect.isEmpty() && !this.isSlotContainerWidget;
        }

        public boolean isMovable() {
            return isMovableWidget(
                    this.className,
                    this.rect,
                    this.visible,
                    this.active,
                    this.isEditBox,
                    this.isRecipeBookButton,
                    this.isSlotContainerWidget,
                    this.isExplicitOverlay);
        }
    }

    /**
     * Classifies whether a widget should be eligible for relocation when overlapping.
     * Excludes invisible/inactive widgets, huge panels (&gt;= 60px), EditBoxes, the vanilla
     * recipe book button, MC 26.4 SlotGroup/SlotWidget wrappers, TrashSlot, and lock overlays.
     */
    public static boolean isMovableWidget(
            String className,
            UiRect rect,
            boolean visible,
            boolean active,
            boolean isEditBox,
            boolean isRecipeBookButton,
            boolean isSlotContainerWidget,
            boolean isExplicitOverlay) {
        if (!visible || !active || rect == null || rect.isEmpty()) {
            return false;
        }
        if (rect.width() >= MAX_MOVABLE_SIZE || rect.height() >= MAX_MOVABLE_SIZE) {
            return false;
        }
        if (isEditBox || isRecipeBookButton || isSlotContainerWidget || isExplicitOverlay) {
            return false;
        }
        return !hasExcludedClassMarker(className);
    }

    public static boolean hasExcludedClassMarker(String className) {
        if (className == null || className.isEmpty()) {
            return false;
        }
        String lower = className.toLowerCase(Locale.ROOT);
        for (String marker : EXCLUDED_CLASS_MARKERS) {
            if (lower.contains(marker)) {
                return true;
            }
        }
        // Curios slot visibility toggles sit intentionally on top of Curios slots.
        return lower.contains("curios") && lower.contains("renderbutton");
    }

    /**
     * Returns {@code true} for Creative survival-tab buttons that hide and reposition
     * themselves every frame in {@code extractContents}. On {@code Init.Post}, Creative
     * is still on a non-Survival tab whose 9x5 grid covers their coordinates.
     */
    public static boolean isSelfManagedCreativeWidget(boolean isCreativeScreen, String className) {
        if (!isCreativeScreen || className == null || className.isEmpty()) {
            return false;
        }
        String lower = className.toLowerCase(Locale.ROOT);
        return lower.equals("com.curseforge.macabrefix.eye.client.macabreeyeclientforge$eyebutton")
                || lower.equals("com.aetherteam.aether.client.gui.component.inventory.accessorybutton");
    }

    /**
     * Computes deterministic relocations for any movable widget colliding with a slot box,
     * a forbidden zone (e.g. FTB Library sidebar), or another visible active widget.
     *
     * @return map of {@code widgetEntry.id()} to its new non-overlapping {@link UiRect};
     *         entries that did not need to move are omitted.
     */
    public static Map<Integer, UiRect> solve(
            ScreenBounds bounds,
            List<UiRect> slotBoxes,
            List<UiRect> forbiddenZones,
            List<WidgetEntry> widgets) {
        Map<Integer, UiRect> moves = new LinkedHashMap<>();
        if (bounds == null || widgets == null || widgets.isEmpty()) {
            return moves;
        }

        List<UiRect> slots = slotBoxes != null ? slotBoxes : List.of();
        List<UiRect> forbidden = forbiddenZones != null ? forbiddenZones : List.of();

        // Deterministic processing order: top-to-bottom, left-to-right, then original id.
        List<WidgetEntry> ordered = new ArrayList<>(widgets);
        ordered.sort(Comparator
                .comparingInt((WidgetEntry w) -> w.rect().y())
                .thenComparingInt(w -> w.rect().x())
                .thenComparingInt(WidgetEntry::id));

        // Seed fixed obstacles with every eligible non-movable widget first so movable
        // buttons always yield to search bars, recipe-book toggles, and panels.
        List<UiRect> occupiedWidgets = new ArrayList<>();
        List<WidgetEntry> movables = new ArrayList<>();
        for (WidgetEntry entry : ordered) {
            if (!entry.isEligibleObstacle()) {
                continue;
            }
            if (entry.isMovable()) {
                movables.add(entry);
            } else {
                occupiedWidgets.add(entry.rect());
            }
        }

        // First pass: keep every clean movable widget anchored where it already is.
        List<WidgetEntry> colliding = new ArrayList<>();
        for (WidgetEntry entry : movables) {
            UiRect rect = entry.rect();
            boolean hitsSlot = intersectsAny(rect, slots, 0);
            boolean hitsForbidden = intersectsAny(rect, forbidden, 0);
            boolean hitsWidget = intersectsAny(rect, occupiedWidgets, 0);
            if (!hitsSlot && !hitsForbidden && !hitsWidget) {
                occupiedWidgets.add(rect);
            } else {
                colliding.add(entry);
            }
        }

        if (colliding.isEmpty()) {
            return moves;
        }

        int minX = SCREEN_MARGIN;
        int minY = SCREEN_MARGIN;
        int maxX = Math.max(minX + 1, bounds.screenWidth() - SCREEN_MARGIN);
        int maxY = Math.max(minY + 1, bounds.screenHeight() - SCREEN_MARGIN);

        // Second pass: relocate colliding widgets onto the nearest clean anchor rail.
        for (WidgetEntry entry : colliding) {
            UiRect orig = entry.rect();
            boolean hitsForbidden = intersectsAny(orig, forbidden, 0);

            UiRect placed = findCleanPlacement(
                    orig, bounds, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, hitsForbidden, WIDGET_GAP);
            if (placed == null) {
                placed = findCleanPlacement(
                        orig, bounds, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, hitsForbidden, 0);
            }
            if (placed == null) {
                placed = findGridFallback(
                        orig, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, WIDGET_GAP);
            }
            if (placed == null) {
                placed = findGridFallback(
                        orig, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, 0);
            }

            if (placed != null && (placed.x() != orig.x() || placed.y() != orig.y())) {
                moves.put(entry.id(), placed);
                occupiedWidgets.add(placed);
            } else {
                occupiedWidgets.add(orig);
            }
        }

        return moves;
    }

    private static UiRect findCleanPlacement(
            UiRect orig,
            ScreenBounds bounds,
            List<UiRect> slots,
            List<UiRect> forbidden,
            List<UiRect> occupiedWidgets,
            int minX,
            int minY,
            int maxX,
            int maxY,
            boolean prioritizeSidebarEscape,
            int widgetGap) {
        int w = orig.width();
        int h = orig.height();

        if (prioritizeSidebarEscape) {
            UiRect escaped = tryEscapeForbiddenZones(
                    orig, forbidden, slots, occupiedWidgets, minX, minY, maxX, maxY, widgetGap);
            if (escaped != null) {
                return escaped;
            }
        }

        List<UiRect> candidates = new ArrayList<>();

        // 1. Right panel rail (preferred for Inventory/Crafting/Chest buttons).
        addVerticalRailCandidates(candidates, bounds.panelRight() + RAIL_GAP, orig.y(), w, h, +1, minX, minY, maxX, maxY);
        // 2. Above panel rail.
        addHorizontalRailCandidates(candidates, bounds.panelTop() - h - RAIL_GAP, orig.x(), w, h, -1, minX, minY, maxX, maxY);
        // 3. Below panel rail.
        addHorizontalRailCandidates(candidates, bounds.panelBottom() + RAIL_GAP, orig.x(), w, h, +1, minX, minY, maxX, maxY);
        // 4. Left panel rail.
        addVerticalRailCandidates(candidates, bounds.panelLeft() - w - RAIL_GAP, orig.y(), w, h, -1, minX, minY, maxX, maxY);

        for (UiRect candidate : candidates) {
            if (isClean(candidate, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, widgetGap)) {
                return candidate;
            }
        }
        return null;
    }

    private static UiRect tryEscapeForbiddenZones(
            UiRect orig,
            List<UiRect> forbidden,
            List<UiRect> slots,
            List<UiRect> occupiedWidgets,
            int minX,
            int minY,
            int maxX,
            int maxY,
            int widgetGap) {
        int w = orig.width();
        int h = orig.height();
        int maxForbiddenRight = 0;
        int maxForbiddenBottom = 0;
        boolean matched = false;
        for (UiRect zone : forbidden) {
            if (orig.intersects(zone)) {
                matched = true;
                maxForbiddenRight = Math.max(maxForbiddenRight, zone.right());
                maxForbiddenBottom = Math.max(maxForbiddenBottom, zone.bottom());
            }
        }
        if (!matched) {
            return null;
        }

        // First try sliding directly below the top-left sidebar (keeps top-left tools grouped together).
        int belowY = maxForbiddenBottom + RAIL_GAP;
        for (int col = 0; col < 10; col++) {
            int cx = clampX(orig.x() + col * (w + WIDGET_GAP), w, minX, maxX);
            UiRect below = new UiRect(cx, belowY, w, h);
            if (isClean(below, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, widgetGap)) {
                return below;
            }
        }
        // Then try directly right of the sidebar at the original row (stepping right cleanly).
        int rightStartX = maxForbiddenRight + RAIL_GAP;
        for (int col = 0; col < 10; col++) {
            int cx = rightStartX + col * (w + WIDGET_GAP);
            UiRect right = new UiRect(cx, clampY(orig.y(), h, minY, maxY), w, h);
            if (isClean(right, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, widgetGap)) {
                return right;
            }
        }
        return null;
    }

    private static void addVerticalRailCandidates(
            List<UiRect> out,
            int baseX,
            int preferredY,
            int w,
            int h,
            int dirX,
            int minX,
            int minY,
            int maxX,
            int maxY) {
        int colStep = w + WIDGET_GAP;
        int rowStep = Math.max(2, h + WIDGET_GAP);
        for (int col = 0; col < 4; col++) {
            int x = baseX + dirX * col * colStep;
            if (x < minX || x + w > maxX) {
                continue;
            }
            int startY = clampY(preferredY, h, minY, maxY);
            out.add(new UiRect(x, startY, w, h));
            for (int delta = 1; delta <= 14; delta++) {
                int yDown = startY + delta * rowStep;
                if (yDown + h <= maxY) {
                    out.add(new UiRect(x, yDown, w, h));
                }
                int yUp = startY - delta * rowStep;
                if (yUp >= minY) {
                    out.add(new UiRect(x, yUp, w, h));
                }
            }
        }
    }

    private static void addHorizontalRailCandidates(
            List<UiRect> out,
            int baseY,
            int preferredX,
            int w,
            int h,
            int dirY,
            int minX,
            int minY,
            int maxX,
            int maxY) {
        int rowStep = h + WIDGET_GAP;
        int colStep = Math.max(2, w + WIDGET_GAP);
        for (int row = 0; row < 4; row++) {
            int y = baseY + dirY * row * rowStep;
            if (y < minY || y + h > maxY) {
                continue;
            }
            int startX = clampX(preferredX, w, minX, maxX);
            out.add(new UiRect(startX, y, w, h));
            for (int delta = 1; delta <= 16; delta++) {
                int xRight = startX + delta * colStep;
                if (xRight + w <= maxX) {
                    out.add(new UiRect(xRight, y, w, h));
                }
                int xLeft = startX - delta * colStep;
                if (xLeft >= minX) {
                    out.add(new UiRect(xLeft, y, w, h));
                }
            }
        }
    }

    private static UiRect findGridFallback(
            UiRect orig,
            List<UiRect> slots,
            List<UiRect> forbidden,
            List<UiRect> occupiedWidgets,
            int minX,
            int minY,
            int maxX,
            int maxY,
            int widgetGap) {
        int w = orig.width();
        int h = orig.height();
        int limitX = maxX - w;
        int limitY = maxY - h;
        if (limitX < minX || limitY < minY) {
            return null;
        }
        UiRect best = null;
        long bestDistSq = Long.MAX_VALUE;
        for (int y = minY; y <= limitY; y += 4) {
            for (int x = minX; x <= limitX; x += 4) {
                UiRect candidate = new UiRect(x, y, w, h);
                long distSq = candidate.distanceSquaredTo(orig.x(), orig.y());
                if (distSq >= bestDistSq) {
                    continue;
                }
                if (isClean(candidate, slots, forbidden, occupiedWidgets, minX, minY, maxX, maxY, widgetGap)) {
                    best = candidate;
                    bestDistSq = distSq;
                }
            }
        }
        return best;
    }

    private static boolean isClean(
            UiRect candidate,
            List<UiRect> slots,
            List<UiRect> forbidden,
            List<UiRect> occupiedWidgets,
            int minX,
            int minY,
            int maxX,
            int maxY,
            int widgetGap) {
        return candidate.isWithin(minX, minY, maxX, maxY)
                && !intersectsAny(candidate, slots, 0)
                && !intersectsAny(candidate, forbidden, 0)
                && !intersectsAny(candidate, occupiedWidgets, widgetGap);
    }

    private static boolean intersectsAny(UiRect target, List<UiRect> others, int pad) {
        for (UiRect other : others) {
            if (target.intersectsWithPadding(other, pad)) {
                return true;
            }
        }
        return false;
    }

    private static int clampX(int x, int w, int minX, int maxX) {
        return Math.max(minX, Math.min(x, Math.max(minX, maxX - w)));
    }

    private static int clampY(int y, int h, int minY, int maxY) {
        return Math.max(minY, Math.min(y, Math.max(minY, maxY - h)));
    }
}
