package com.oalgocraft.client.skills.hud;

import com.oalgocraft.client.skills.anim.NodeGlowClock;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.ui.UiRect;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.network.chat.Component;
import net.minecraft.util.FormattedCharSequence;

/**
 * Pure MC 26.4 {@link GuiGraphicsExtractor} HUD overlay renderer for the animated 10-branch
 * constellation skills screen.
 *
 * <p>Renders:
 * <ol>
 *   <li>Top glassmorphic header bar ({@code #CC0B1022} with celestial sheen &amp; accent border):
 *       constellation title, zero-lockout multi-branch badge, pulsing available-points pill,
 *       spent/total badge, smoothly lerped XP progress bar with branch-tinted shimmer highlight,
 *       and interactive search bar with blinking caret, match-count badge &amp; clear button.</li>
 *   <li>Responsive left 10-branch quick-jump filter rail (1-column or 2-column compact grid
 *       with color dot, localized label, and {@code unlocked/14} counter).</li>
 *   <li>Bottom-right floating control dock ({@code -}, {@code zoom%}, {@code +}, {@code Center/0},
 *       {@code Reset}, and {@code Classic/Vanilla UI} toggle).</li>
 *   <li>Rich screen-clamped node tooltip card (or micro-tooltip on hovered HUD pills/controls).</li>
 *   <li>Centered Reset Confirmation modal dialog so players never misclick a full refund.</li>
 * </ol>
 *
 * <p>Strictly Vulkan-safe: uses only MC 26.4 {@link GuiGraphicsExtractor} 2D primitives.
 */
public final class SkillsHudRenderer {
    private static final int DEFAULT_SPENT_LIMIT = 110;

    private final SkillTooltipRenderer tooltipRenderer;

    public SkillsHudRenderer() {
        this(new SkillTooltipRenderer());
    }

    public SkillsHudRenderer(SkillTooltipRenderer tooltipRenderer) {
        this.tooltipRenderer = tooltipRenderer == null ? new SkillTooltipRenderer() : tooltipRenderer;
    }

    public SkillTooltipRenderer tooltipRenderer() {
        return tooltipRenderer;
    }

    /**
     * Renders the complete HUD overlay, tooltips, and optional reset-confirmation modal.
     * Advances {@link GuiGraphicsExtractor#nextStratum()} cleanly between main chrome,
     * floating tooltips, and modal overlays.
     */
    public void render(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            NodeGlowClock clock,
            HudRenderState state,
            int mouseX,
            int mouseY) {
        if (gui == null || font == null || layout == null) {
            return;
        }
        ConstellationMeta safeMeta = meta == null ? ConstellationMeta.EMPTY : meta;
        SkillsStateSnapshot safeSnap = snapshot == null ? SkillsStateSnapshot.EMPTY : snapshot;
        HudRenderState safeState = state == null ? HudRenderState.DEFAULT : state;

        float fade = clock != null ? clock.getOpenFade() : 1.0f;
        if (fade <= 0.01f) {
            return;
        }

        // Sync target XP progress into the smoothing clock every frame.
        if (clock != null) {
            float targetXp = safeSnap.isMaxLevel() ? 1.0f : safeSnap.xpProgress();
            clock.setTargetXpProgress(targetXp);
        }

        int activeAccentRgb = resolveActiveAccentRgb(safeMeta, safeState);
        HudHitResult hoverHit = safeState.resetConfirmOpen()
                ? layout.hitTest(mouseX, mouseY, safeState.hasSearchQuery(), true)
                : layout.hitTest(mouseX, mouseY, safeState.hasSearchQuery(), false);

        // Layer 1: Primary glassmorphic HUD chrome
        renderTopBar(gui, font, layout, safeMeta, safeSnap, clock, safeState, activeAccentRgb, hoverHit, fade);
        renderBranchRail(gui, font, layout, safeMeta, safeSnap, safeState, hoverHit, fade);
        renderControlDock(gui, font, layout, safeSnap, safeState, hoverHit, fade);

        // Layer 2: Rich node tooltip OR HUD micro-tooltip on dedicated stratum
        if (!safeState.resetConfirmOpen()) {
            String tooltipNodeId = safeState.activeTooltipNodeId();
            NodeMeta tooltipNode = tooltipNodeId != null ? safeMeta.nodeOrNull(tooltipNodeId) : null;
            if (tooltipNode != null) {
                gui.nextStratum();
                tooltipRenderer.renderNodeTooltip(
                        gui,
                        font,
                        layout,
                        safeMeta,
                        safeSnap,
                        tooltipNode,
                        safeState.activeTooltipAnchorX(),
                        safeState.activeTooltipAnchorY(),
                        safeState.activeTooltipAnchorRadius(),
                        clock,
                        fade);
            } else if (hoverHit.isHit()) {
                renderHoverMicroTooltip(gui, font, layout, safeMeta, safeSnap, safeState, hoverHit, mouseX, mouseY, fade);
            }
        }

        // Layer 3: Reset confirmation modal on topmost stratum
        if (safeState.resetConfirmOpen()) {
            gui.nextStratum();
            renderResetConfirmModal(gui, font, layout, hoverHit, fade);
        }
    }

    private void renderTopBar(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            NodeGlowClock clock,
            HudRenderState state,
            int activeAccentRgb,
            HudHitResult hoverHit,
            float fade) {
        UiRect bar = layout.topBar();
        drawGlassPanel(gui, bar, activeAccentRgb, fade);

        // 1. Constellation Title
        UiRect titleRect = layout.titleArea();
        String title = HudText.tr(HudText.KEY_TITLE, "Celestial Constellation");
        String fittedTitle = HudText.ellipsize(font, title, Math.max(12, titleRect.width() - 4));
        int titleY = titleRect.y() + Math.max(0, (titleRect.height() - font.lineHeight) / 2);
        gui.text(font, fittedTitle, titleRect.x() + 2, titleY,
                HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, fade), true);

        // 2. Compact Multi-Branch Zero-Lockout Badge
        UiRect badgeRect = layout.multiBranchBadge();
        String bannerText = switch (layout.density()) {
            case WIDE -> HudText.tr(HudText.KEY_MULTI_BRANCH_BANNER,
                    "No Branch Lockout - Combine Any Constellations Freely");
            case MEDIUM -> HudText.tr(HudText.KEY_SUBTITLE, "10-Branch Multi-Class Astrolabe");
            default -> HudText.tr(HudText.KEY_SUBTITLE, "10 Branches");
        };
        gui.fill(badgeRect.x(), badgeRect.y(), badgeRect.right(), badgeRect.bottom(),
                HudPalette.withAlpha(HudPalette.shadeRgb(activeAccentRgb, 0.22f), 0.72f * fade));
        gui.outline(badgeRect.x(), badgeRect.y(), badgeRect.width(), badgeRect.height(),
                HudPalette.withAlpha(activeAccentRgb, 0.45f * fade));
        // Small accent marker dot on the left of the badge
        int dotSize = Math.min(4, Math.max(2, badgeRect.height() - 4));
        int dotY = badgeRect.y() + (badgeRect.height() - dotSize) / 2;
        gui.fill(badgeRect.x() + 3, dotY, badgeRect.x() + 3 + dotSize, dotY + dotSize,
                HudPalette.withAlpha(activeAccentRgb, 0.95f * fade));
        String fittedBanner = HudText.ellipsize(font, bannerText, Math.max(8, badgeRect.width() - dotSize - 8));
        int bannerY = badgeRect.y() + Math.max(0, (badgeRect.height() - font.lineHeight) / 2);
        gui.text(font, fittedBanner, badgeRect.x() + dotSize + 6, bannerY,
                HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade), false);

        // 3. Prominent Points Available Pill (pulses gently when points > 0!)
        renderPointsPill(gui, font, layout, snapshot, clock, fade);

        // 4. Spent / Total Badge
        renderSpentBadge(gui, font, layout, snapshot, fade);

        // 5. Animated Level & XP Progress Bar (smooth lerped width + branch-tinted shimmer!)
        renderXpBar(gui, font, layout, snapshot, clock, activeAccentRgb, fade);

        // 6. Compact Search Bar (focused highlight + blinking caret + match badge + clear 'x')
        renderSearchBox(gui, font, layout, clock, state, hoverHit, activeAccentRgb, fade);
    }

    private void renderPointsPill(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            SkillsStateSnapshot snapshot,
            NodeGlowClock clock,
            float fade) {
        UiRect r = layout.pointsPill();
        int points = snapshot.pointsAvailable();
        boolean hasPoints = points > 0;
        float breath = (hasPoints && clock != null) ? clock.getAffordableBreath() : (hasPoints ? 0.75f : 0.0f);

        if (hasPoints) {
            // Soft pulsing outer aura around the pill
            int auraColor = HudPalette.withAlpha(HudPalette.ACCENT_GOLD_RGB, (0.12f + 0.24f * breath) * fade);
            gui.fill(r.x() - 1, r.y() - 1, r.right() + 1, r.bottom() + 1, auraColor);
            int bg = HudPalette.scaleAlpha(HudPalette.lerpArgb(0xD4231A0B, 0xE63D2D0E, breath), fade);
            int border = HudPalette.scaleAlpha(HudPalette.lerpArgb(0xCCBD8B2D, 0xFFFFE8A3, breath), fade);
            gui.fill(r.x(), r.y(), r.right(), r.bottom(), bg);
            gui.outline(r.x(), r.y(), r.width(), r.height(), border);
        } else {
            gui.fill(r.x(), r.y(), r.right(), r.bottom(), HudPalette.scaleAlpha(HudPalette.PILL_BG, fade));
            gui.outline(r.x(), r.y(), r.width(), r.height(), HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, fade));
        }

        String label = layout.density() == HudLayout.Density.WIDE
                ? HudText.tr(HudText.KEY_POINTS_AVAILABLE, "Available Points: %d", points)
                : HudText.tr(HudText.KEY_POINTS_AVAILABLE, "Pts: %d", points);
        if (font.width(label) > r.width() - 6) {
            label = "Pts: " + points;
        }
        String fitted = HudText.ellipsize(font, label, Math.max(8, r.width() - 6));
        int textColor = hasPoints
                ? HudPalette.scaleAlpha(HudPalette.TEXT_GOLD, fade)
                : HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade);
        int textY = r.y() + Math.max(0, (r.height() - font.lineHeight) / 2);
        gui.centeredText(font, fitted, r.centerX(), textY, textColor);
    }

    private void renderSpentBadge(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            SkillsStateSnapshot snapshot,
            float fade) {
        UiRect r = layout.spentBadge();
        gui.fill(r.x(), r.y(), r.right(), r.bottom(), HudPalette.scaleAlpha(HudPalette.PILL_BG, fade));
        gui.outline(r.x(), r.y(), r.width(), r.height(), HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, fade));

        int spent = snapshot.spentPoints();
        int limit = snapshot.effectiveSpentLimit() > 0 ? snapshot.effectiveSpentLimit() : DEFAULT_SPENT_LIMIT;
        String label = HudText.tr(HudText.KEY_POINTS_SPENT, "Spent: %d / %d", spent, limit);
        if (font.width(label) > r.width() - 6) {
            label = spent + "/" + limit;
        }
        String fitted = HudText.ellipsize(font, label, Math.max(8, r.width() - 6));
        int textY = r.y() + Math.max(0, (r.height() - font.lineHeight) / 2);
        gui.centeredText(font, fitted, r.centerX(), textY, HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade));
    }

    private void renderXpBar(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            SkillsStateSnapshot snapshot,
            NodeGlowClock clock,
            int shimmerAccentRgb,
            float fade) {
        UiRect r = layout.xpBar();
        gui.fill(r.x(), r.y(), r.right(), r.bottom(), HudPalette.scaleAlpha(HudPalette.XP_TRACK_BG, fade));

        int innerX = r.x() + 1;
        int innerY = r.y() + 1;
        int innerW = Math.max(0, r.width() - 2);
        int innerH = Math.max(0, r.height() - 2);

        float displayProgress = clock != null
                ? clock.getDisplayXpProgress()
                : (snapshot.isMaxLevel() ? 1.0f : snapshot.xpProgress());
        int fillW = Math.min(innerW, Math.max(0, Math.round(innerW * HudPalette.clamp01(displayProgress))));

        if (fillW > 0 && innerH > 0) {
            int darkFill = HudPalette.withAlpha(HudPalette.shadeRgb(shimmerAccentRgb, 0.52f), 0.90f * fade);
            int brightFill = HudPalette.withAlpha(HudPalette.tintTowardWhite(shimmerAccentRgb, 0.18f), 0.92f * fade);
            gui.fillGradient(innerX, innerY, innerX + fillW, innerY + innerH, brightFill, darkFill);

            // Top specular highlight line along filled progress
            gui.fill(innerX, innerY, innerX + fillW, innerY + 1,
                    HudPalette.withAlpha(HudPalette.tintTowardWhite(shimmerAccentRgb, 0.65f), 0.55f * fade));

            // Animated branch-tinted shimmer sweep clipped strictly to filled XP bar
            if (fillW >= 6) {
                float phase = clock != null ? clock.getShimmerPhase() : 0.5f;
                int shimmerW = Math.max(10, Math.min(44, innerW / 4));
                int sweepStart = innerX - shimmerW;
                int sweepSpan = innerW + shimmerW * 2;
                int sx = sweepStart + Math.round(phase * sweepSpan);
                int shimmerRgb = HudPalette.tintTowardWhite(shimmerAccentRgb, 0.72f);

                gui.enableScissor(innerX, innerY, innerX + fillW, innerY + innerH);
                try {
                    gui.fill(sx, innerY, sx + shimmerW, innerY + innerH,
                            HudPalette.withAlpha(shimmerRgb, 0.16f * fade));
                    int coreX0 = sx + shimmerW / 4;
                    int coreX1 = sx + (shimmerW * 3) / 4;
                    if (coreX1 > coreX0) {
                        gui.fill(coreX0, innerY, coreX1, innerY + innerH,
                                HudPalette.withAlpha(0xFFFFFF, 0.28f * fade));
                    }
                } finally {
                    gui.disableScissor();
                }
            }
        }

        gui.outline(r.x(), r.y(), r.width(), r.height(), HudPalette.withAlpha(shimmerAccentRgb, 0.52f * fade));

        // Centered level / XP readout
        String xpText;
        if (snapshot.isMaxLevel()) {
            xpText = HudText.tr(HudText.KEY_HUD_LEVEL_MAX, "Max Skill Level (%d)", snapshot.level());
        } else {
            xpText = HudText.tr(
                    HudText.KEY_HUD_XP_PROGRESS,
                    "Skill Level %d - %d / %d XP",
                    snapshot.level(),
                    snapshot.xp(),
                    snapshot.xpNeeded());
        }
        if (font.width(xpText) > r.width() - 8) {
            xpText = snapshot.isMaxLevel()
                    ? ("Lv." + snapshot.level() + " MAX")
                    : ("Lv." + snapshot.level() + " " + snapshot.xp() + "/" + snapshot.xpNeeded());
        }
        String fittedXp = HudText.ellipsize(font, xpText, Math.max(8, r.width() - 6));
        int textY = r.y() + Math.max(0, (r.height() - font.lineHeight) / 2);
        gui.centeredText(font, fittedXp, r.centerX(), textY, HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, fade));
    }

    private void renderSearchBox(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            NodeGlowClock clock,
            HudRenderState state,
            HudHitResult hoverHit,
            int activeAccentRgb,
            float fade) {
        UiRect box = layout.searchBox();
        UiRect textRect = layout.searchTextRect();
        UiRect clearBtn = layout.searchClearButton();
        boolean focused = state.searchFocused();
        boolean hasQuery = state.hasSearchQuery();
        boolean hovered = hoverHit.kind() == HudHitResult.Kind.SEARCH_BOX
                || hoverHit.kind() == HudHitResult.Kind.SEARCH_CLEAR;

        int bg = focused ? HudPalette.INPUT_BG_FOCUSED : HudPalette.INPUT_BG;
        int border = focused
                ? HudPalette.withAlpha(activeAccentRgb, 0.92f * fade)
                : (hovered ? HudPalette.scaleAlpha(HudPalette.BORDER_DEFAULT, fade)
                        : HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, fade));
        gui.fill(box.x(), box.y(), box.right(), box.bottom(), HudPalette.scaleAlpha(bg, fade));
        gui.outline(box.x(), box.y(), box.width(), box.height(), border);

        // Optional compact match count badge positioned right before the clear 'x' button
        int badgeReservedW = 0;
        if (hasQuery && state.searchMatchCount() >= 0 && box.width() >= 70) {
            int count = state.searchMatchCount();
            String badgeText = String.valueOf(count);
            int badgeW = Math.min(26, font.width(badgeText) + 6);
            int badgeH = Math.max(8, box.height() - 4);
            int badgeX = clearBtn.x() - badgeW - 2;
            int badgeY = box.y() + (box.height() - badgeH) / 2;
            if (badgeX > textRect.x() + 18) {
                int badgeRgb = count > 0 ? HudPalette.ACCENT_GOLD_RGB : HudPalette.ACCENT_CRIMSON_RGB;
                gui.fill(badgeX, badgeY, badgeX + badgeW, badgeY + badgeH,
                        HudPalette.withAlpha(HudPalette.shadeRgb(badgeRgb, 0.25f), 0.90f * fade));
                gui.outline(badgeX, badgeY, badgeW, badgeH, HudPalette.withAlpha(badgeRgb, 0.72f * fade));
                int by = badgeY + Math.max(0, (badgeH - font.lineHeight) / 2);
                gui.centeredText(font, badgeText, badgeX + badgeW / 2, by,
                        HudPalette.withAlpha(HudPalette.tintTowardWhite(badgeRgb, 0.72f), fade));
                badgeReservedW = badgeW + 4;
            }
        }

        // Scissored search text + placeholder + blinking caret
        int tx0 = textRect.x() + 4;
        int ty0 = textRect.y() + 1;
        int tx1 = Math.max(tx0, textRect.right() - badgeReservedW - 2);
        int ty1 = textRect.bottom() - 1;
        int textY = textRect.y() + Math.max(0, (textRect.height() - font.lineHeight) / 2);

        if (tx1 > tx0 && ty1 > ty0) {
            gui.enableScissor(tx0, ty0, tx1, ty1);
            try {
                int availW = tx1 - tx0;
                if (hasQuery) {
                    String visibleQuery = HudText.tailFit(font, state.searchQuery(), Math.max(4, availW - 3));
                    gui.text(font, visibleQuery, tx0, textY,
                            HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, fade), false);
                    if (focused && (clock == null || clock.isCaretVisible())) {
                        int caretX = Math.min(tx1 - 1, tx0 + font.width(visibleQuery) + 1);
                        int caretTop = Math.max(ty0 + 1, textY - 1);
                        int caretBot = Math.min(ty1 - 1, textY + font.lineHeight);
                        if (caretBot > caretTop) {
                            gui.fill(caretX, caretTop, caretX + 1, caretBot,
                                    HudPalette.withAlpha(HudPalette.ACCENT_GOLD_RGB, 0.95f * fade));
                        }
                    }
                } else {
                    if (focused && (clock == null || clock.isCaretVisible())) {
                        int caretTop = Math.max(ty0 + 1, textY - 1);
                        int caretBot = Math.min(ty1 - 1, textY + font.lineHeight);
                        if (caretBot > caretTop) {
                            gui.fill(tx0, caretTop, tx0 + 1, caretBot,
                                    HudPalette.withAlpha(HudPalette.ACCENT_GOLD_RGB, 0.95f * fade));
                        }
                    }
                    String placeholder = HudText.tr(
                            HudText.KEY_SEARCH_PLACEHOLDER,
                            "Search skills, stats, or branches...");
                    String fittedPh = HudText.ellipsize(font, placeholder, Math.max(4, availW - (focused ? 4 : 0)));
                    gui.text(font, fittedPh, tx0 + (focused ? 3 : 0), textY,
                            HudPalette.scaleAlpha(HudPalette.TEXT_MUTED, fade), false);
                }
            } finally {
                gui.disableScissor();
            }
        }

        // Clear 'x' button (shown brightly when search has text)
        if (hasQuery && clearBtn.width() >= 6 && clearBtn.height() >= 6) {
            boolean clearHover = hoverHit.kind() == HudHitResult.Kind.SEARCH_CLEAR;
            int cx0 = clearBtn.x() + 1;
            int cy0 = clearBtn.y() + 2;
            int cx1 = clearBtn.right() - 2;
            int cy1 = clearBtn.bottom() - 2;
            if (clearHover && cx1 > cx0 && cy1 > cy0) {
                gui.fill(cx0, cy0, cx1, cy1, HudPalette.withAlpha(HudPalette.ACCENT_CRIMSON_RGB, 0.35f * fade));
            }
            int xTextColor = clearHover
                    ? HudPalette.scaleAlpha(HudPalette.TEXT_CRIMSON, fade)
                    : HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade);
            int xY = clearBtn.y() + Math.max(0, (clearBtn.height() - font.lineHeight) / 2);
            gui.centeredText(font, "x", clearBtn.centerX(), xY, xTextColor);
        }
    }

    private void renderBranchRail(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            HudRenderState state,
            HudHitResult hoverHit,
            float fade) {
        UiRect rail = layout.branchRail();
        drawGlassPanel(gui, rail, HudPalette.ACCENT_CELESTIAL_RGB, fade);

        // 'All' filter pill
        UiRect allRect = layout.allPill();
        boolean allActive = state.isAllBranchesActive();
        boolean allHover = hoverHit.kind() == HudHitResult.Kind.FILTER_ALL;
        renderPillSurface(gui, allRect, HudPalette.ACCENT_GOLD_RGB, allActive, allHover, fade);

        String allLabel = layout.density() == HudLayout.Density.WIDE
                ? HudText.tr(HudText.KEY_FILTER_ALL, "All Branches")
                : HudText.tr(HudText.KEY_FILTER_ALL, "All");
        if (layout.density() != HudLayout.Density.WIDE && allLabel.indexOf(' ') > 0) {
            // Keep compact pill crisp while still using the localized leading word ("All" / "Tutti").
            String firstWord = allLabel.substring(0, allLabel.indexOf(' '));
            if (font.width(allLabel) > allRect.width() - 26) {
                allLabel = firstWord;
            }
        }
        String allCount = snapshot.totalUnlockedCount() + "/" + Math.max(1, meta.nodeCount());
        drawBranchPillContent(
                gui,
                font,
                allRect,
                HudPalette.ACCENT_GOLD_RGB,
                allLabel,
                allCount,
                allActive,
                layout.branchColumns() == 1,
                fade);

        // 10 Branch pills
        for (HudLayout.BranchPillLayout pill : layout.branchPills()) {
            BranchMeta branch = meta.branchOrNull(pill.branchId());
            boolean active = state.isBranchActive(pill.branchId());
            boolean hovered = hoverHit.kind() == HudHitResult.Kind.FILTER_BRANCH
                    && pill.branchId().equalsIgnoreCase(hoverHit.branchId());
            int accentRgb = branch != null ? branch.accentRgb() : pill.accentRgb();

            renderPillSurface(gui, pill.rect(), accentRgb, active, hovered, fade);

            String label;
            if (layout.density() == HudLayout.Density.WIDE && layout.branchColumns() == 1) {
                label = branch != null ? HudText.branchTitle(branch) : HudText.humanizeId(pill.branchId());
            } else {
                label = branch != null ? HudText.branchShort(branch) : pill.shortFallback();
            }

            int unlocked = snapshot.branchUnlockedCount(pill.branchId());
            int total = Math.max(1, meta.branchNodeCount(pill.branchId()));
            String counter = (pill.rect().width() >= 58)
                    ? (unlocked + "/" + total)
                    : String.valueOf(unlocked);

            drawBranchPillContent(
                    gui,
                    font,
                    pill.rect(),
                    accentRgb,
                    label,
                    counter,
                    active,
                    pill.rect().width() >= 50,
                    fade);
        }
    }

    private void drawBranchPillContent(
            GuiGraphicsExtractor gui,
            Font font,
            UiRect rect,
            int accentRgb,
            String label,
            String counter,
            boolean active,
            boolean showCounter,
            float fade) {
        if (rect.width() <= 8 || rect.height() <= 6) {
            return;
        }
        int leftInset = active ? 5 : 4;
        int dotSize = Math.min(5, Math.max(3, rect.height() - 8));
        int dotY = rect.y() + (rect.height() - dotSize) / 2;
        gui.fill(rect.x() + leftInset, dotY, rect.x() + leftInset + dotSize, dotY + dotSize,
                HudPalette.withAlpha(accentRgb, 0.96f * fade));

        int textX = rect.x() + leftInset + dotSize + 3;
        int textY = rect.y() + Math.max(0, (rect.height() - font.lineHeight) / 2);

        int counterW = 0;
        if (showCounter && counter != null && !counter.isEmpty()) {
            counterW = font.width(counter) + 5;
            if (textX + 12 + counterW < rect.right() - 2) {
                int countColor = active
                        ? HudPalette.withAlpha(HudPalette.tintTowardWhite(accentRgb, 0.72f), fade)
                        : HudPalette.scaleAlpha(HudPalette.TEXT_MUTED, fade);
                gui.text(font, counter, rect.right() - font.width(counter) - 4, textY, countColor, false);
            } else {
                counterW = 0;
            }
        }

        int maxLabelW = Math.max(4, (rect.right() - 3 - counterW) - textX);
        String fitted = HudText.ellipsize(font, label, maxLabelW);
        int labelColor = active
                ? HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, fade)
                : HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade);
        gui.text(font, fitted, textX, textY, labelColor, active);
    }

    private void renderControlDock(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            SkillsStateSnapshot snapshot,
            HudRenderState state,
            HudHitResult hoverHit,
            float fade) {
        UiRect dock = layout.controlDock();
        drawGlassPanel(gui, dock, HudPalette.ACCENT_CELESTIAL_RGB, fade);

        boolean wide = layout.density() == HudLayout.Density.WIDE;
        boolean medium = layout.density() == HudLayout.Density.MEDIUM;

        renderDockButton(gui, font, layout.zoomOutButton(), "-",
                hoverHit.kind() == HudHitResult.Kind.ZOOM_OUT, true, false, fade);

        // Zoom percentage chip
        UiRect zoomRect = layout.zoomLabelRect();
        boolean zoomHover = hoverHit.kind() == HudHitResult.Kind.ZOOM_LABEL;
        gui.fill(zoomRect.x(), zoomRect.y(), zoomRect.right(), zoomRect.bottom(),
                HudPalette.scaleAlpha(zoomHover ? HudPalette.PILL_BG_HOVER : HudPalette.INPUT_BG, fade));
        gui.outline(zoomRect.x(), zoomRect.y(), zoomRect.width(), zoomRect.height(),
                HudPalette.scaleAlpha(zoomHover ? HudPalette.BORDER_DEFAULT : HudPalette.BORDER_SUBTLE, fade));
        String zoomStr = state.zoomPercent() + "%";
        String fittedZoom = HudText.ellipsize(font, zoomStr, Math.max(6, zoomRect.width() - 2));
        gui.centeredText(font, fittedZoom, zoomRect.centerX(),
                zoomRect.y() + Math.max(0, (zoomRect.height() - font.lineHeight) / 2),
                HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade));

        renderDockButton(gui, font, layout.zoomInButton(), "+",
                hoverHit.kind() == HudHitResult.Kind.ZOOM_IN, true, false, fade);

        String centerLabel = wide
                ? HudText.tr(HudText.KEY_BTN_CENTER, "Center")
                : "0";
        renderDockButton(gui, font, layout.centerButton(), centerLabel,
                hoverHit.kind() == HudHitResult.Kind.CENTER, true, false, fade);

        String resetLabel = wide
                ? HudText.tr(HudText.KEY_BTN_RESET, "Reset")
                : (medium ? "Rst" : "R");
        renderDockButton(gui, font, layout.resetButton(), resetLabel,
                hoverHit.kind() == HudHitResult.Kind.RESET, snapshot.canReset(), true, fade);

        String vanillaLabel = wide ? "Classic" : (medium ? "UI" : "V");
        renderDockButton(gui, font, layout.vanillaToggleButton(), vanillaLabel,
                hoverHit.kind() == HudHitResult.Kind.VANILLA_UI, state.vanillaFallbackAvailable(), false, fade);
    }

    private void renderDockButton(
            GuiGraphicsExtractor gui,
            Font font,
            UiRect rect,
            String label,
            boolean hovered,
            boolean enabled,
            boolean dangerAccent,
            float fade) {
        int bg;
        int border;
        int textColor;
        if (!enabled) {
            bg = HudPalette.scaleAlpha(HudPalette.PILL_BG_DISABLED, fade);
            border = HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, 0.55f * fade);
            textColor = HudPalette.scaleAlpha(HudPalette.TEXT_DISABLED, fade);
        } else if (dangerAccent) {
            bg = HudPalette.scaleAlpha(hovered ? HudPalette.DANGER_BG_HOVER : HudPalette.DANGER_BG, fade);
            border = HudPalette.scaleAlpha(HudPalette.DANGER_BORDER, (hovered ? 0.95f : 0.65f) * fade);
            textColor = HudPalette.scaleAlpha(hovered ? HudPalette.TEXT_PRIMARY : HudPalette.TEXT_CRIMSON, fade);
        } else {
            bg = HudPalette.scaleAlpha(hovered ? HudPalette.PILL_BG_HOVER : HudPalette.PILL_BG, fade);
            border = HudPalette.scaleAlpha(hovered ? HudPalette.BORDER_BRIGHT : HudPalette.BORDER_SUBTLE, fade);
            textColor = HudPalette.scaleAlpha(hovered ? HudPalette.TEXT_PRIMARY : HudPalette.TEXT_SECONDARY, fade);
        }
        gui.fill(rect.x(), rect.y(), rect.right(), rect.bottom(), bg);
        gui.outline(rect.x(), rect.y(), rect.width(), rect.height(), border);
        String fitted = HudText.ellipsize(font, label, Math.max(4, rect.width() - 3));
        int textY = rect.y() + Math.max(0, (rect.height() - font.lineHeight) / 2);
        gui.centeredText(font, fitted, rect.centerX(), textY, textColor);
    }

    private void renderHoverMicroTooltip(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            HudRenderState state,
            HudHitResult hit,
            int mouseX,
            int mouseY,
            float fade) {
        String title = null;
        String subtitle = null;
        int accentRgb = HudPalette.ACCENT_CELESTIAL_RGB;

        switch (hit.kind()) {
            case FILTER_ALL -> {
                title = HudText.tr(HudText.KEY_FILTER_ALL, "All Branches");
                subtitle = HudText.tr(HudText.KEY_FILTER_ALL_TOOLTIP, "Display all 10 constellation branches");
                accentRgb = HudPalette.ACCENT_GOLD_RGB;
            }
            case FILTER_BRANCH -> {
                BranchMeta b = meta.branchOrNull(hit.branchId());
                if (b != null) {
                    String bTitle = HudText.branchTitle(b);
                    int unlocked = snapshot.branchUnlockedCount(b.id());
                    int total = Math.max(1, meta.branchNodeCount(b.id()));
                    title = HudText.tr(HudText.KEY_FILTER_BRANCH_TOOLTIP, "Focus branch: %s", bTitle)
                            + " (" + unlocked + "/" + total + ")";
                    subtitle = HudText.branchTagline(b);
                    accentRgb = b.accentRgb();
                }
            }
            case SEARCH_CLEAR -> {
                title = HudText.tr(HudText.KEY_SEARCH_CLEAR, "Clear search");
                accentRgb = HudPalette.ACCENT_CRIMSON_RGB;
            }
            case SEARCH_BOX -> {
                if (state.hasSearchQuery() && state.searchMatchCount() >= 0) {
                    int n = state.searchMatchCount();
                    title = n > 0
                            ? HudText.tr(HudText.KEY_SEARCH_RESULTS, "%d matching skills", n)
                            : HudText.tr(HudText.KEY_SEARCH_NO_RESULTS, "No matching skills");
                    accentRgb = n > 0 ? HudPalette.ACCENT_GOLD_RGB : HudPalette.ACCENT_CRIMSON_RGB;
                }
            }
            case ZOOM_OUT -> {
                title = HudText.tr(HudText.KEY_BTN_ZOOM_OUT, "Zoom Out");
                subtitle = HudText.tr(HudText.KEY_BTN_ZOOM_OUT_TOOLTIP, "Zoom out of the star map");
            }
            case ZOOM_IN -> {
                title = HudText.tr(HudText.KEY_BTN_ZOOM_IN, "Zoom In");
                subtitle = HudText.tr(HudText.KEY_BTN_ZOOM_IN_TOOLTIP, "Zoom into the star map");
            }
            case ZOOM_LABEL -> {
                title = HudText.tr(HudText.KEY_HUD_ZOOM_LEVEL, "Zoom: %d%%", state.zoomPercent());
                subtitle = HudText.tr(HudText.KEY_BTN_CENTER_TOOLTIP, "Recenter view on the Origin Nexus");
            }
            case CENTER -> {
                title = HudText.tr(HudText.KEY_BTN_CENTER, "Center") + " (0)";
                subtitle = HudText.tr(HudText.KEY_BTN_CENTER_TOOLTIP, "Recenter view on the Origin Nexus");
                accentRgb = HudPalette.ACCENT_GOLD_RGB;
            }
            case RESET -> {
                title = HudText.tr(HudText.KEY_BTN_RESET, "Reset");
                subtitle = HudText.tr(HudText.KEY_BTN_RESET_TOOLTIP, "Refund all spent skill points");
                accentRgb = HudPalette.ACCENT_CRIMSON_RGB;
            }
            case VANILLA_UI -> {
                title = "Classic Puffish UI";
                subtitle = "Switch to the default Puffish Skills view";
            }
            default -> {
                return;
            }
        }

        if (title != null && !title.isBlank()) {
            gui.nextStratum();
            tooltipRenderer.renderMicroTooltip(gui, font, layout, title, subtitle, mouseX, mouseY, accentRgb, fade);
        }
    }

    private void renderResetConfirmModal(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            HudHitResult hoverHit,
            float fade) {
        // Darkened scrim over full viewport
        gui.fill(0, 0, layout.screenWidth(), layout.screenHeight(),
                HudPalette.scaleAlpha(HudPalette.MODAL_SCRIM, fade));

        HudLayout.ResetModalLayout modalLayout = layout.resetModal();
        UiRect modal = modalLayout.modalRect();

        // Drop shadow + modal card
        gui.fill(modal.x() + 3, modal.y() + 4, modal.right() + 3, modal.bottom() + 4,
                HudPalette.withAlpha(0x000000, 0.55f * fade));
        gui.fillGradient(modal.x(), modal.y(), modal.right(), modal.bottom(),
                HudPalette.scaleAlpha(HudPalette.MODAL_BG_TOP, fade),
                HudPalette.scaleAlpha(HudPalette.MODAL_BG_BOTTOM, fade));
        gui.fill(modal.x(), modal.y(), modal.right(), modal.y() + 2,
                HudPalette.withAlpha(HudPalette.ACCENT_CRIMSON_RGB, 0.95f * fade));
        gui.outline(modal.x(), modal.y(), modal.width(), modal.height(),
                HudPalette.withAlpha(HudPalette.ACCENT_CRIMSON_RGB, 0.72f * fade));

        int pad = modal.width() < 200 ? 6 : 12;
        int innerW = Math.max(24, modal.width() - pad * 2);
        String title = HudText.tr(HudText.KEY_RESET_CONFIRM_TITLE, "Reset Constellation?");
        String body = HudText.tr(
                HudText.KEY_RESET_CONFIRM_BODY,
                "All unlocked skills will be refunded and your spent points returned. This cannot be undone.");
        String cancelText = HudText.tr(HudText.KEY_RESET_CONFIRM_CANCEL, "Cancel");
        String confirmText = HudText.tr(HudText.KEY_RESET_CONFIRM_YES, "Confirm Reset");

        int y = modal.y() + 2 + pad;
        String fittedTitle = HudText.ellipsize(font, title, innerW);
        gui.centeredText(font, fittedTitle, modal.centerX(), y,
                HudPalette.scaleAlpha(HudPalette.TEXT_GOLD, fade));
        y += font.lineHeight + 5;

        gui.fill(modal.x() + pad, y - 2, modal.right() - pad, y - 1,
                HudPalette.withAlpha(HudPalette.ACCENT_CRIMSON_RGB, 0.35f * fade));

        int maxBodyBottom = modalLayout.confirmCancelButton().y() - 5;
        int bodyColor = HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, fade);
        for (FormattedCharSequence line : font.split(Component.literal(body), innerW)) {
            if (y + font.lineHeight > maxBodyBottom) {
                break;
            }
            gui.text(font, line, modal.x() + pad, y, bodyColor, false);
            y += font.lineHeight + 2;
        }

        // Cancel button (neutral) + Confirm Reset button (danger crimson)
        renderDockButton(gui, font, modalLayout.confirmCancelButton(), cancelText,
                hoverHit.kind() == HudHitResult.Kind.RESET_CONFIRM_CANCEL, true, false, fade);
        renderDockButton(gui, font, modalLayout.confirmYesButton(), confirmText,
                hoverHit.kind() == HudHitResult.Kind.RESET_CONFIRM_YES, true, true, fade);
    }

    private static void drawGlassPanel(GuiGraphicsExtractor gui, UiRect rect, int accentRgb, float fade) {
        if (rect.isEmpty()) {
            return;
        }
        // Dark translucent obsidian-indigo base (#CC0B1022)
        gui.fill(rect.x(), rect.y(), rect.right(), rect.bottom(),
                HudPalette.scaleAlpha(HudPalette.PANEL_BG, fade));
        // Subtle top glass sheen
        int sheenH = Math.max(4, rect.height() / 3);
        gui.fillGradient(
                rect.x() + 1,
                rect.y() + 1,
                rect.right() - 1,
                Math.min(rect.bottom() - 1, rect.y() + 1 + sheenH),
                HudPalette.scaleAlpha(HudPalette.PANEL_SHEEN_TOP, fade),
                HudPalette.PANEL_SHEEN_BOTTOM);
        // Subtle outer border + 1px luminous top accent edge
        gui.outline(rect.x(), rect.y(), rect.width(), rect.height(),
                HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, fade));
        gui.fill(rect.x() + 1, rect.y(), rect.right() - 1, rect.y() + 1,
                HudPalette.withAlpha(accentRgb, 0.58f * fade));
    }

    private static void renderPillSurface(
            GuiGraphicsExtractor gui,
            UiRect rect,
            int accentRgb,
            boolean active,
            boolean hovered,
            float fade) {
        if (rect.isEmpty()) {
            return;
        }
        int bg;
        int border;
        if (active) {
            bg = HudPalette.withAlpha(HudPalette.shadeRgb(accentRgb, 0.28f), 0.88f * fade);
            border = HudPalette.withAlpha(accentRgb, 0.90f * fade);
        } else if (hovered) {
            bg = HudPalette.scaleAlpha(HudPalette.PILL_BG_HOVER, fade);
            border = HudPalette.withAlpha(accentRgb, 0.65f * fade);
        } else {
            bg = HudPalette.scaleAlpha(HudPalette.PILL_BG, fade);
            border = HudPalette.scaleAlpha(HudPalette.BORDER_SUBTLE, fade);
        }
        gui.fill(rect.x(), rect.y(), rect.right(), rect.bottom(), bg);
        gui.outline(rect.x(), rect.y(), rect.width(), rect.height(), border);
        if (active && rect.height() > 2) {
            gui.fill(rect.x() + 1, rect.y() + 1, rect.x() + 3, rect.bottom() - 1,
                    HudPalette.withAlpha(accentRgb, 0.98f * fade));
        }
    }

    private static int resolveActiveAccentRgb(ConstellationMeta meta, HudRenderState state) {
        if (meta != null && state != null && !state.isAllBranchesActive()) {
            BranchMeta branch = meta.branchOrNull(state.activeBranchFilter());
            if (branch != null) {
                return branch.accentRgb();
            }
        }
        return HudPalette.ACCENT_CELESTIAL_RGB;
    }
}
