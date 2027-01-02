package com.oalgocraft.client.skills.hud;

import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.ui.UiRect;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Pure-Java responsive HUD rectangle solver for the animated constellation skills UI.
 *
 * <p>Guarantees zero overlapping rectangles and strict screen-bounds containment across
 * all desktop and high-GUI-scale viewports ({@code 854x480}, {@code 1280x720} at GUI scales 1-4,
 * {@code 1920x1080}, and compact fallbacks). Zero Minecraft or OpenGL dependencies so unit tests
 * can validate layout invariants headlessly.
 */
public record HudLayout(
        int screenWidth,
        int screenHeight,
        Density density,
        int branchColumns,
        UiRect topBar,
        UiRect titleArea,
        UiRect multiBranchBadge,
        UiRect pointsPill,
        UiRect spentBadge,
        UiRect xpBar,
        UiRect searchBox,
        UiRect searchTextRect,
        UiRect searchClearButton,
        UiRect branchRail,
        UiRect allPill,
        List<BranchPillLayout> branchPills,
        UiRect controlDock,
        UiRect zoomOutButton,
        UiRect zoomLabelRect,
        UiRect zoomInButton,
        UiRect centerButton,
        UiRect resetButton,
        UiRect vanillaToggleButton,
        UiRect canvasSafeArea,
        ResetModalLayout resetModal) {

    public enum Density {
        WIDE,
        MEDIUM,
        COMPACT
    }

    public record BranchPillLayout(
            String branchId,
            String shortFallback,
            int accentRgb,
            boolean isAllPill,
            UiRect rect) {
        public BranchPillLayout {
            branchId = branchId == null ? "" : branchId;
            shortFallback = shortFallback == null ? "" : shortFallback;
        }
    }

    public record ResetModalLayout(
            UiRect modalRect,
            UiRect confirmCancelButton,
            UiRect confirmYesButton) {}

    public HudLayout {
        branchPills = branchPills == null ? List.of() : List.copyOf(branchPills);
    }

    /** Solves HUD layout for {@code meta.branches()} at the given GUI-scaled viewport dimensions. */
    public static HudLayout solve(int screenWidth, int screenHeight, ConstellationMeta meta) {
        List<BranchMeta> branches = meta == null ? List.of() : meta.branches();
        return solve(screenWidth, screenHeight, branches);
    }

    /** Convenience solver synthesizing {@code branchCount} placeholder branches for layout tests. */
    public static HudLayout solve(int screenWidth, int screenHeight, int branchCount) {
        int count = Math.max(0, branchCount);
        List<BranchMeta> synthetic = new ArrayList<>(count);
        for (int i = 0; i < count; i++) {
            String id = "branch_" + i;
            synthetic.add(new BranchMeta(
                    id,
                    i < (count / 2) ? "industry" : "combat",
                    "B" + i,
                    i * (360.0 / Math.max(1, count)),
                    18.0,
                    "#5DA9E9",
                    HudPalette.ACCENT_CELESTIAL_RGB,
                    "#1A2B4C",
                    0x1A2B4C,
                    "",
                    "oalgocraft.skill.branch." + id + ".title",
                    "oalgocraft.skill.branch." + id + ".short",
                    "oalgocraft.skill.branch." + id + ".tagline",
                    "",
                    List.of(),
                    0,
                    0));
        }
        return solve(screenWidth, screenHeight, synthetic);
    }

    /**
     * Primary deterministic layout solver.
     *
     * <p>Produces pairwise-disjoint top-level panels ({@code topBar}, {@code branchRail},
     * {@code controlDock}, {@code canvasSafeArea}), disjoint top-bar controls, disjoint
     * branch filter pills (1-column rail when height allows, wrapping cleanly to a 2-column
     * rail in tight high-GUI-scale viewports), disjoint control dock buttons, and a centered
     * reset confirmation modal layout.
     */
    public static HudLayout solve(int rawScreenWidth, int rawScreenHeight, List<BranchMeta> rawBranches) {
        int screenW = Math.max(160, rawScreenWidth);
        int screenH = Math.max(100, rawScreenHeight);
        List<BranchMeta> branches = rawBranches == null ? List.of() : rawBranches;

        Density density = classifyDensity(screenW, screenH);

        int marginX;
        int marginY;
        int sectionGap;
        int topBarH;
        int topPadX;
        int topPadY;
        int topGap;
        int topRowGap;

        switch (density) {
            case WIDE -> {
                marginX = 6;
                marginY = 4;
                sectionGap = 6;
                topBarH = 44;
                topPadX = 6;
                topPadY = 4;
                topGap = 5;
                topRowGap = 4;
            }
            case MEDIUM -> {
                marginX = 4;
                marginY = 3;
                sectionGap = 4;
                topBarH = 36;
                topPadX = 4;
                topPadY = 3;
                topGap = 4;
                topRowGap = 3;
            }
            default -> {
                marginX = 2;
                marginY = 2;
                sectionGap = 3;
                topBarH = clamp(screenH / 6, 20, 28);
                topPadX = 3;
                topPadY = 2;
                topGap = 2;
                topRowGap = 2;
            }
        }

        // ---- 1. Top glassmorphic header bar ----
        UiRect topBar = new UiRect(marginX, marginY, Math.max(16, screenW - marginX * 2), topBarH);
        int innerX = topBar.x() + topPadX;
        int innerW = Math.max(12, topBar.width() - topPadX * 2);

        int availInnerH = Math.max(6, topBarH - topPadY * 2 - topRowGap);
        int row1H = Math.max(3, (availInnerH * 58) / 100);
        int row1Y = topBar.y() + topPadY;
        int row2Y = row1Y + row1H + topRowGap;
        int row2H = Math.max(3, topBar.bottom() - topPadY - row2Y);

        int row1UsableW = Math.max(8, innerW - topGap * 3);
        int[] row1Widths = allocateRow1Widths(density, row1UsableW);
        int titleW = row1Widths[0];
        int pointsW = row1Widths[1];
        int spentW = row1Widths[2];
        int searchW = row1Widths[3];

        UiRect titleArea = new UiRect(innerX, row1Y, titleW, row1H);
        UiRect pointsPill = new UiRect(titleArea.right() + topGap, row1Y, pointsW, row1H);
        UiRect spentBadge = new UiRect(pointsPill.right() + topGap, row1Y, spentW, row1H);
        UiRect searchBox = new UiRect(spentBadge.right() + topGap, row1Y, searchW, row1H);

        int clearW = clamp(row1H, 8, Math.max(8, searchBox.width() / 4));
        if (clearW >= searchBox.width()) {
            clearW = Math.max(1, searchBox.width() / 3);
        }
        UiRect searchTextRect = new UiRect(
                searchBox.x(),
                searchBox.y(),
                Math.max(1, searchBox.width() - clearW),
                searchBox.height());
        UiRect searchClearButton = new UiRect(
                searchTextRect.right(),
                searchBox.y(),
                Math.max(1, searchBox.right() - searchTextRect.right()),
                searchBox.height());

        int row2UsableW = Math.max(6, innerW - topGap);
        int badgeW = switch (density) {
            case WIDE -> clamp((int) (row2UsableW * 0.34), 130, 290);
            case MEDIUM -> clamp(titleW, 80, 140);
            default -> Math.max(4, titleW);
        };
        int maxBadgeW = Math.max(4, row2UsableW - 12);
        badgeW = Math.min(badgeW, maxBadgeW);
        int xpW = Math.max(4, row2UsableW - badgeW);

        UiRect multiBranchBadge = new UiRect(innerX, row2Y, badgeW, row2H);
        UiRect xpBar = new UiRect(multiBranchBadge.right() + topGap, row2Y, xpW, row2H);

        // ---- 2. Bottom-right compact floating control dock ----
        int dockPad = density == Density.WIDE ? 3 : 2;
        int dockGap = density == Density.WIDE ? 3 : 2;
        int dockBtnH = switch (density) {
            case WIDE -> 18;
            case MEDIUM -> 16;
            default -> Math.min(14, Math.max(10, (screenH - topBar.bottom() - sectionGap * 2) / 6));
        };
        int dockH = dockBtnH + dockPad * 2;
        int[] baseDockBtnW = switch (density) {
            case WIDE -> new int[] { 20, 40, 20, 46, 44, 48 };
            case MEDIUM -> new int[] { 16, 30, 16, 26, 28, 24 };
            default -> new int[] { 13, 24, 13, 16, 16, 16 };
        };
        int maxAllowedDockW = Math.max(54, (screenW * 54) / 100);
        int[] dockBtnW = fitButtonWidths(baseDockBtnW, dockPad, dockGap, maxAllowedDockW);
        int dockW = dockPad * 2 + dockGap * (dockBtnW.length - 1);
        for (int bw : dockBtnW) {
            dockW += bw;
        }
        int dockX = Math.max(marginX, screenW - marginX - dockW);
        int dockY = Math.max(topBar.bottom() + sectionGap, screenH - marginY - dockH);
        UiRect controlDock = new UiRect(dockX, dockY, dockW, dockH);

        int bx = controlDock.x() + dockPad;
        int by = controlDock.y() + dockPad;
        UiRect zoomOutButton = new UiRect(bx, by, dockBtnW[0], dockBtnH);
        bx = zoomOutButton.right() + dockGap;
        UiRect zoomLabelRect = new UiRect(bx, by, dockBtnW[1], dockBtnH);
        bx = zoomLabelRect.right() + dockGap;
        UiRect zoomInButton = new UiRect(bx, by, dockBtnW[2], dockBtnH);
        bx = zoomInButton.right() + dockGap;
        UiRect centerButton = new UiRect(bx, by, dockBtnW[3], dockBtnH);
        bx = centerButton.right() + dockGap;
        UiRect resetButton = new UiRect(bx, by, dockBtnW[4], dockBtnH);
        bx = resetButton.right() + dockGap;
        UiRect vanillaToggleButton = new UiRect(bx, by, dockBtnW[5], dockBtnH);

        // ---- 3. Left responsive 10-Branch Quick-Jump Filter Rail ----
        int railX = marginX;
        int railTop = topBar.bottom() + sectionGap;
        int maxRailWBeforeDock = controlDock.x() - sectionGap - railX;
        boolean railClearsDockHorizontally = maxRailWBeforeDock >= 48;
        int railMaxBottom = railClearsDockHorizontally
                ? (screenH - marginY)
                : Math.max(railTop + 16, controlDock.y() - sectionGap);
        int availRailH = Math.max(16, railMaxBottom - railTop);

        int railPad = density == Density.WIDE ? 4 : (density == Density.MEDIUM ? 3 : 2);
        int pillGap = density == Density.WIDE ? 3 : (density == Density.MEDIUM ? 2 : 1);
        int branchCount = branches.size();

        int minOneColPillH = density == Density.WIDE ? 18 : 15;
        int neededOneColH = railPad * 2 + (1 + branchCount) * minOneColPillH + branchCount * pillGap;
        int branchColumns = (branchCount > 2 && neededOneColH > availRailH) ? 2 : 1;

        int preferredRailW;
        if (branchColumns == 1) {
            preferredRailW = switch (density) {
                case WIDE -> (screenW >= 900 ? 132 : 116);
                case MEDIUM -> 84;
                default -> 74;
            };
        } else {
            preferredRailW = (screenW >= 310) ? 96 : 86;
        }
        int maxRailW = railClearsDockHorizontally
                ? Math.min(maxRailWBeforeDock, Math.max(48, (screenW * 38) / 100))
                : Math.max(48, (screenW * 40) / 100);
        int railW = clamp(preferredRailW, Math.min(44, maxRailW), maxRailW);
        int railInnerW = Math.max(12, railW - railPad * 2);

        int totalRows = branchColumns == 1
                ? (1 + branchCount)
                : (1 + (branchCount + 1) / 2);
        int maxPillH = density == Density.WIDE ? 22 : (density == Density.MEDIUM ? 17 : 15);
        int usablePillH = Math.max(totalRows, availRailH - railPad * 2 - Math.max(0, totalRows - 1) * pillGap);
        int pillH = clamp(usablePillH / Math.max(1, totalRows), 6, maxPillH);

        // If extremely tight viewport causes even pillH=6 to exceed availRailH, shrink gap to 1 then pillH
        while (railPad * 2 + totalRows * pillH + Math.max(0, totalRows - 1) * pillGap > availRailH) {
            if (pillGap > 1) {
                pillGap--;
            } else if (pillH > 4) {
                pillH--;
            } else if (railPad > 1) {
                railPad--;
            } else {
                break;
            }
        }

        int actualRailH = Math.min(
                availRailH,
                railPad * 2 + totalRows * pillH + Math.max(0, totalRows - 1) * pillGap);
        UiRect branchRail = new UiRect(railX, railTop, railW, actualRailH);

        int px = branchRail.x() + railPad;
        int py = branchRail.y() + railPad;
        UiRect allPill = new UiRect(px, py, railInnerW, pillH);

        List<BranchPillLayout> branchPills = new ArrayList<>(branchCount);
        int cursorY = allPill.bottom() + pillGap;
        if (branchColumns == 1) {
            for (int i = 0; i < branchCount; i++) {
                BranchMeta b = branches.get(i);
                UiRect pillRect = new UiRect(px, cursorY, railInnerW, pillH);
                branchPills.add(new BranchPillLayout(
                        b.id(),
                        shortFallbackFor(b),
                        b.accentRgb(),
                        false,
                        pillRect));
                cursorY = pillRect.bottom() + pillGap;
            }
        } else {
            int colGap = Math.max(1, pillGap);
            int colW = Math.max(6, (railInnerW - colGap) / 2);
            int rightColX = px + colW + colGap;
            int rightColW = Math.max(6, (px + railInnerW) - rightColX);
            for (int i = 0; i < branchCount; i++) {
                BranchMeta b = branches.get(i);
                int row = i / 2;
                int col = i % 2;
                int rx = col == 0 ? px : rightColX;
                int rw = col == 0 ? colW : rightColW;
                int ry = cursorY + row * (pillH + pillGap);
                UiRect pillRect = new UiRect(rx, ry, rw, pillH);
                branchPills.add(new BranchPillLayout(
                        b.id(),
                        shortFallbackFor(b),
                        b.accentRgb(),
                        false,
                        pillRect));
            }
        }

        // ---- 4. Center Safe Canvas Area (strictly disjoint from all HUD chrome) ----
        int canvasX = branchRail.right() + sectionGap;
        int canvasY = topBar.bottom() + sectionGap;
        int canvasRight = screenW - marginX;
        int canvasBottom = controlDock.y() - sectionGap;
        UiRect canvasSafeArea = new UiRect(
                canvasX,
                canvasY,
                Math.max(0, canvasRight - canvasX),
                Math.max(0, canvasBottom - canvasY));

        // ---- 5. Centered Reset Confirmation Modal ----
        ResetModalLayout resetModal = solveResetModal(screenW, screenH);

        return new HudLayout(
                screenW,
                screenH,
                density,
                branchColumns,
                topBar,
                titleArea,
                multiBranchBadge,
                pointsPill,
                spentBadge,
                xpBar,
                searchBox,
                searchTextRect,
                searchClearButton,
                branchRail,
                allPill,
                Collections.unmodifiableList(branchPills),
                controlDock,
                zoomOutButton,
                zoomLabelRect,
                zoomInButton,
                centerButton,
                resetButton,
                vanillaToggleButton,
                canvasSafeArea,
                resetModal);
    }

    /**
     * Solves a screen-clamped rectangle for a tooltip card anchored near a skill node.
     * Prefers placing the card to the right of the node, flips left near the right viewport edge,
     * avoids overlapping the top header bar whenever space permits, and guarantees strict clamping
     * inside {@code [0, 0, screenWidth, screenHeight]}.
     */
    public static UiRect solveTooltipRect(
            int anchorX,
            int anchorY,
            int nodeRadiusPx,
            int cardWidth,
            int cardHeight,
            int screenWidth,
            int screenHeight,
            UiRect topBar) {
        int safeW = Math.max(1, screenWidth);
        int safeH = Math.max(1, screenHeight);
        int margin = safeW < 360 ? 3 : 6;
        int minX = Math.min(margin, safeW - 1);
        int maxX = Math.max(minX + 1, safeW - margin);
        int minY = Math.min(margin, safeH - 1);
        if (topBar != null && !topBar.isEmpty()) {
            int belowTop = topBar.bottom() + 4;
            if (belowTop + Math.min(cardHeight, 40) < safeH - margin) {
                minY = Math.max(minY, belowTop);
            }
        }
        int maxY = Math.max(minY + 1, safeH - margin);

        int clampedW = clamp(cardWidth, 1, maxX - minX);
        int clampedH = clamp(cardHeight, 1, maxY - minY);
        int offset = Math.max(8, nodeRadiusPx + 10);

        int rightCandidate = anchorX + offset;
        int leftCandidate = anchorX - offset - clampedW;

        int chosenX;
        if (rightCandidate + clampedW <= maxX) {
            chosenX = rightCandidate;
        } else if (leftCandidate >= minX) {
            chosenX = leftCandidate;
        } else {
            // Pick whichever side has more room, then clamp cleanly.
            int spaceRight = maxX - anchorX;
            int spaceLeft = anchorX - minX;
            chosenX = spaceRight >= spaceLeft ? rightCandidate : leftCandidate;
        }
        chosenX = clamp(chosenX, minX, maxX - clampedW);

        int chosenY = clamp(anchorY - clampedH / 3, minY, maxY - clampedH);
        return new UiRect(chosenX, chosenY, clampedW, clampedH);
    }

    /** Convenience overload using this layout's viewport and {@link #topBar()}. */
    public UiRect solveTooltipRect(int anchorX, int anchorY, int nodeRadiusPx, int cardWidth, int cardHeight) {
        return solveTooltipRect(anchorX, anchorY, nodeRadiusPx, cardWidth, cardHeight, screenWidth, screenHeight, topBar);
    }

    /** Solves the centered Reset Confirmation Modal and its two disjoint action buttons. */
    public static ResetModalLayout solveResetModal(int rawScreenWidth, int rawScreenHeight) {
        int screenW = Math.max(120, rawScreenWidth);
        int screenH = Math.max(80, rawScreenHeight);
        int pad = screenW < 360 ? 6 : 12;
        int modalW = clamp(Math.min(280, screenW - 16), Math.min(110, screenW - 8), Math.max(110, screenW - 8));
        int modalH = clamp(Math.min(116, screenH - 16), Math.min(72, screenH - 8), Math.max(72, screenH - 8));
        int mx = (screenW - modalW) / 2;
        int my = (screenH - modalH) / 2;
        UiRect modalRect = new UiRect(mx, my, modalW, modalH);

        int btnGap = screenW < 360 ? 6 : 10;
        int btnH = screenH < 200 ? 16 : 20;
        int btnY = modalRect.bottom() - pad - btnH;
        int innerW = Math.max(20, modalW - pad * 2);
        int btnW = Math.max(8, (innerW - btnGap) / 2);

        UiRect cancelBtn = new UiRect(modalRect.x() + pad, btnY, btnW, btnH);
        UiRect confirmBtn = new UiRect(
                cancelBtn.right() + btnGap,
                btnY,
                Math.max(8, (modalRect.right() - pad) - (cancelBtn.right() + btnGap)),
                btnH);

        return new ResetModalLayout(modalRect, cancelBtn, confirmBtn);
    }

    /** Hit-tests all active HUD controls at the given GUI-scaled pointer coordinates. */
    public HudHitResult hitTest(double mouseX, double mouseY, boolean searchHasText, boolean resetModalOpen) {
        if (resetModalOpen) {
            if (resetModal.confirmYesButton().contains(mouseX, mouseY)) {
                return HudHitResult.of(HudHitResult.Kind.RESET_CONFIRM_YES);
            }
            if (resetModal.confirmCancelButton().contains(mouseX, mouseY)) {
                return HudHitResult.of(HudHitResult.Kind.RESET_CONFIRM_CANCEL);
            }
            return HudHitResult.of(HudHitResult.Kind.RESET_MODAL_BACKDROP);
        }

        if (searchHasText && searchClearButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.SEARCH_CLEAR);
        }
        if (searchBox.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.SEARCH_BOX);
        }

        if (allPill.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.FILTER_ALL);
        }
        for (BranchPillLayout pill : branchPills) {
            if (pill.rect().contains(mouseX, mouseY)) {
                return HudHitResult.branch(pill.branchId());
            }
        }

        if (zoomOutButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.ZOOM_OUT);
        }
        if (zoomLabelRect.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.ZOOM_LABEL);
        }
        if (zoomInButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.ZOOM_IN);
        }
        if (centerButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.CENTER);
        }
        if (resetButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.RESET);
        }
        if (vanillaToggleButton.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.VANILLA_UI);
        }

        if (topBar.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.TOP_BAR_BLOCKER);
        }
        if (branchRail.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.BRANCH_RAIL_BLOCKER);
        }
        if (controlDock.contains(mouseX, mouseY)) {
            return HudHitResult.of(HudHitResult.Kind.CONTROL_DOCK_BLOCKER);
        }
        return HudHitResult.NONE;
    }

    /** Returns {@code true} if {@code (mouseX, mouseY)} falls over any HUD panel or open modal. */
    public boolean isOverHud(double mouseX, double mouseY, boolean resetModalOpen) {
        return resetModalOpen
                || topBar.contains(mouseX, mouseY)
                || branchRail.contains(mouseX, mouseY)
                || controlDock.contains(mouseX, mouseY);
    }

    /** Top-level non-overlapping HUD and safe-canvas regions. */
    public List<UiRect> topLevelRegions() {
        return List.of(topBar, branchRail, controlDock, canvasSafeArea);
    }

    /** All child rectangles laid out inside {@link #topBar()}. */
    public List<UiRect> topBarChildren() {
        return List.of(titleArea, multiBranchBadge, pointsPill, spentBadge, xpBar, searchBox);
    }

    /** {@link #allPill()} followed by every branch filter pill rectangle. */
    public List<UiRect> allBranchPillRects() {
        List<UiRect> rects = new ArrayList<>(1 + branchPills.size());
        rects.add(allPill);
        for (BranchPillLayout pill : branchPills) {
            rects.add(pill.rect());
        }
        return Collections.unmodifiableList(rects);
    }

    /** All button and readout rectangles laid out inside {@link #controlDock()}. */
    public List<UiRect> controlDockChildren() {
        return List.of(
                zoomOutButton,
                zoomLabelRect,
                zoomInButton,
                centerButton,
                resetButton,
                vanillaToggleButton);
    }

    /** All pairwise-disjoint interactive hitboxes across the main HUD (excluding modal). */
    public List<UiRect> interactiveHitboxes() {
        List<UiRect> rects = new ArrayList<>(8 + branchPills.size());
        rects.add(searchTextRect);
        rects.add(searchClearButton);
        rects.add(allPill);
        for (BranchPillLayout pill : branchPills) {
            rects.add(pill.rect());
        }
        rects.add(zoomOutButton);
        rects.add(zoomLabelRect);
        rects.add(zoomInButton);
        rects.add(centerButton);
        rects.add(resetButton);
        rects.add(vanillaToggleButton);
        return Collections.unmodifiableList(rects);
    }

    /**
     * Verifies all zero-overlap invariants across top-level regions, top-bar children,
     * search sub-rects, branch pills, control dock buttons, and reset modal buttons.
     */
    public boolean hasAnyOverlap() {
        if (anyPairIntersects(topLevelRegions())) {
            return true;
        }
        if (anyPairIntersects(topBarChildren())) {
            return true;
        }
        if (searchTextRect.intersects(searchClearButton)) {
            return true;
        }
        if (anyPairIntersects(allBranchPillRects())) {
            return true;
        }
        if (anyPairIntersects(controlDockChildren())) {
            return true;
        }
        if (anyPairIntersects(interactiveHitboxes())) {
            return true;
        }
        return resetModal.confirmCancelButton().intersects(resetModal.confirmYesButton());
    }

    /** Verifies every panel, child element, and modal rect lies strictly within viewport bounds. */
    public boolean allWithinBounds() {
        for (UiRect r : topLevelRegions()) {
            if (!r.isWithin(0, 0, screenWidth, screenHeight)) {
                return false;
            }
        }
        for (UiRect r : topBarChildren()) {
            if (!r.isWithin(topBar.x(), topBar.y(), topBar.right(), topBar.bottom())) {
                return false;
            }
        }
        if (!searchTextRect.isWithin(searchBox.x(), searchBox.y(), searchBox.right(), searchBox.bottom())
                || !searchClearButton.isWithin(searchBox.x(), searchBox.y(), searchBox.right(), searchBox.bottom())) {
            return false;
        }
        for (UiRect r : allBranchPillRects()) {
            if (!r.isWithin(branchRail.x(), branchRail.y(), branchRail.right(), branchRail.bottom())) {
                return false;
            }
        }
        for (UiRect r : controlDockChildren()) {
            if (!r.isWithin(controlDock.x(), controlDock.y(), controlDock.right(), controlDock.bottom())) {
                return false;
            }
        }
        UiRect modal = resetModal.modalRect();
        return modal.isWithin(0, 0, screenWidth, screenHeight)
                && resetModal.confirmCancelButton().isWithin(modal.x(), modal.y(), modal.right(), modal.bottom())
                && resetModal.confirmYesButton().isWithin(modal.x(), modal.y(), modal.right(), modal.bottom());
    }

    public static boolean anyPairIntersects(List<UiRect> rects) {
        int n = rects.size();
        for (int i = 0; i < n; i++) {
            UiRect a = rects.get(i);
            for (int j = i + 1; j < n; j++) {
                if (a.intersects(rects.get(j))) {
                    return true;
                }
            }
        }
        return false;
    }

    private static Density classifyDensity(int w, int h) {
        if (w >= 600 && h >= 300) {
            return Density.WIDE;
        }
        if (w >= 400 && h >= 210) {
            return Density.MEDIUM;
        }
        return Density.COMPACT;
    }

    private static int[] allocateRow1Widths(Density density, int usableW) {
        int titleW;
        int pointsW;
        int spentW;
        int searchW;

        if (density == Density.WIDE) {
            titleW = clamp((int) (usableW * 0.28), 130, 260);
            pointsW = clamp((int) (usableW * 0.21), 110, 175);
            spentW = clamp((int) (usableW * 0.16), 84, 130);
            searchW = usableW - titleW - pointsW - spentW;
            if (searchW < 116) {
                titleW = (usableW * 27) / 100;
                pointsW = (usableW * 21) / 100;
                spentW = (usableW * 16) / 100;
                searchW = usableW - titleW - pointsW - spentW;
            }
        } else if (density == Density.MEDIUM) {
            titleW = clamp((int) (usableW * 0.25), 84, 140);
            pointsW = clamp((int) (usableW * 0.23), 74, 118);
            spentW = clamp((int) (usableW * 0.17), 54, 86);
            searchW = usableW - titleW - pointsW - spentW;
            if (searchW < 76) {
                titleW = (usableW * 25) / 100;
                pointsW = (usableW * 23) / 100;
                spentW = (usableW * 17) / 100;
                searchW = usableW - titleW - pointsW - spentW;
            }
        } else {
            titleW = Math.max(2, (usableW * 26) / 100);
            pointsW = Math.max(2, (usableW * 24) / 100);
            spentW = Math.max(2, (usableW * 16) / 100);
            searchW = Math.max(2, usableW - titleW - pointsW - spentW);
        }

        // Strict upper-bound normalization so sum == usableW.
        int sum = titleW + pointsW + spentW + searchW;
        if (sum > usableW) {
            int excess = sum - usableW;
            int takeSearch = Math.min(excess, Math.max(0, searchW - 2));
            searchW -= takeSearch;
            excess -= takeSearch;
            int takeTitle = Math.min(excess, Math.max(0, titleW - 2));
            titleW -= takeTitle;
            excess -= takeTitle;
            int takePoints = Math.min(excess, Math.max(0, pointsW - 2));
            pointsW -= takePoints;
            excess -= takePoints;
            spentW = Math.max(2, spentW - excess);
        }
        return new int[] { titleW, pointsW, spentW, searchW };
    }

    private static int[] fitButtonWidths(int[] baseWidths, int pad, int gap, int maxTotalWidth) {
        int[] out = baseWidths.clone();
        int overhead = pad * 2 + gap * (out.length - 1);
        int sum = 0;
        for (int w : out) {
            sum += w;
        }
        int budget = Math.max(out.length * 4, maxTotalWidth - overhead);
        if (sum <= budget) {
            return out;
        }
        double scale = (double) budget / (double) sum;
        int allocated = 0;
        for (int i = 0; i < out.length; i++) {
            out[i] = Math.max(4, (int) Math.floor(out[i] * scale));
            allocated += out[i];
        }
        // Trim any rounding overflow from the widest cells.
        while (allocated > budget) {
            int widestIdx = 0;
            for (int i = 1; i < out.length; i++) {
                if (out[i] > out[widestIdx]) {
                    widestIdx = i;
                }
            }
            if (out[widestIdx] <= 4) {
                break;
            }
            out[widestIdx]--;
            allocated--;
        }
        return out;
    }

    private static String shortFallbackFor(BranchMeta b) {
        if (b == null || b.id().isBlank()) {
            return "BRN";
        }
        String id = b.id();
        return id.substring(0, Math.min(3, id.length())).toUpperCase(java.util.Locale.ROOT);
    }

    private static int clamp(int value, int min, int max) {
        if (max < min) {
            return min;
        }
        return Math.max(min, Math.min(max, value));
    }
}
