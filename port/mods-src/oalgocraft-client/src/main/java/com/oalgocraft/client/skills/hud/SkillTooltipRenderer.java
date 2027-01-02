package com.oalgocraft.client.skills.hud;

import com.oalgocraft.client.skills.anim.NodeGlowClock;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.BridgeMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillDefinitionInfo;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.ui.UiRect;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.network.chat.Component;
import net.minecraft.util.FormattedCharSequence;

/**
 * Pure MC 26.4 {@link GuiGraphicsExtractor} renderer for rich skill node tooltip cards
 * and compact HUD control/branch micro-tooltips.
 *
 * <p>Strictly Vulkan-safe (pure 2D GUI extraction API only). All cards are strictly clamped
 * inside viewport bounds via {@link HudLayout#solveTooltipRect}.
 */
public final class SkillTooltipRenderer {
    private static final int CARD_PAD_X = 8;
    private static final int CARD_PAD_Y = 7;
    private static final int LINE_GAP = 2;
    private static final int SECTION_GAP = 5;
    private static final int MAX_CARD_WIDTH = 248;
    private static final int MIN_CARD_WIDTH = 152;

    /** Renders the rich node tooltip card anchored near {@code (anchorX, anchorY)}, clamped to viewport bounds. */
    public void renderNodeTooltip(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            ConstellationMeta meta,
            SkillsStateSnapshot snapshot,
            NodeMeta node,
            int anchorX,
            int anchorY,
            int anchorRadiusPx,
            NodeGlowClock clock,
            float screenFade) {
        if (gui == null || font == null || layout == null || meta == null || node == null) {
            return;
        }
        SkillsStateSnapshot safeSnap = snapshot == null ? SkillsStateSnapshot.EMPTY : snapshot;
        float tooltipAlpha = clock != null ? clock.getTooltipAlpha() : 1.0f;
        float alpha = HudPalette.clamp01(tooltipAlpha * screenFade);
        if (alpha <= 0.02f) {
            return;
        }

        float scale = clock != null ? clock.getTooltipScale() : 1.0f;
        float offsetY = clock != null ? clock.getTooltipOffsetY() : 0.0f;

        SkillNodeState state = safeSnap.stateOf(node.id());
        boolean modMissing = safeSnap.isModMissing(node.id());
        SkillDefinitionInfo def = safeSnap.definitionOf(node.id()).orElse(null);

        int effectiveCost = def != null ? def.cost() : node.cost();
        int effectiveReqSpent = def != null ? Math.max(def.requiredSpentPoints(), node.requiredSpentPoints())
                : node.requiredSpentPoints();

        BranchMeta branch = meta.branchOrNull(node.branch());
        BridgeMeta bridge = node.isBridge() ? meta.bridgeOrNull(node.id()) : null;

        int accentRgb = node.accentRgb();
        int accentSecondaryRgb = accentRgb;
        String branchBadgeText;
        if (bridge != null) {
            accentRgb = bridge.colorARgb();
            accentSecondaryRgb = bridge.colorBRgb();
            BranchMeta bA = meta.branchOrNull(bridge.branchA());
            BranchMeta bB = meta.branchOrNull(bridge.branchB());
            String nameA = bA != null ? HudText.branchTitle(bA) : HudText.humanizeId(bridge.branchA());
            String nameB = bB != null ? HudText.branchTitle(bB) : HudText.humanizeId(bridge.branchB());
            branchBadgeText = HudText.tr(HudText.KEY_TOOLTIP_BRIDGE_CONNECTS, "%s & %s", nameA, nameB);
        } else if (branch != null) {
            accentRgb = branch.accentRgb();
            accentSecondaryRgb = accentRgb;
            branchBadgeText = HudText.branchTitle(branch);
        } else if (node.isNexus()) {
            accentRgb = HudPalette.ACCENT_GOLD_RGB;
            accentSecondaryRgb = HudPalette.ACCENT_GOLD_WARM_RGB;
            branchBadgeText = HudText.tr(HudText.KEY_TITLE, "Celestial Constellation");
        } else {
            branchBadgeText = HudText.humanizeId(node.branch());
        }

        String tierText = HudText.tierLabel(node.tier());
        String titleText = HudText.nodeTitle(node, def);
        String descText = HudText.nodeDescription(node, def);
        String extraDesc = (def != null && !def.extraDescription().isBlank()
                && !def.extraDescription().equals(descText))
                ? def.extraDescription()
                : "";

        String costText = effectiveCost <= 0
                ? HudText.tr(HudText.KEY_TOOLTIP_FREE, "Cost: Free")
                : HudText.tr(HudText.KEY_TOOLTIP_COST, "Cost: %d pt", effectiveCost);
        String stateText = HudText.stateLabel(state, modMissing);

        List<FooterLine> footerLines = buildFooterLines(
                node, state, modMissing, effectiveCost, effectiveReqSpent, safeSnap);

        int maxAllowedW = Math.max(100, layout.screenWidth() - 16);
        int cardW = Math.min(MAX_CARD_WIDTH, maxAllowedW);
        if (cardW < MIN_CARD_WIDTH && maxAllowedW >= MIN_CARD_WIDTH) {
            cardW = MIN_CARD_WIDTH;
        }
        int contentW = Math.max(48, cardW - CARD_PAD_X * 2);

        List<FormattedCharSequence> titleLines = font.split(Component.literal(titleText), contentW);
        List<FormattedCharSequence> descLines = descText.isEmpty()
                ? List.of()
                : font.split(Component.literal(descText), contentW);
        List<FormattedCharSequence> extraLines = extraDesc.isEmpty()
                ? List.of()
                : font.split(Component.literal(extraDesc), contentW);

        List<WrappedFooter> wrappedFooters = new ArrayList<>(footerLines.size());
        for (FooterLine fl : footerLines) {
            wrappedFooters.add(new WrappedFooter(
                    font.split(Component.literal(fl.text()), contentW),
                    fl.argb()));
        }

        int pillH = font.lineHeight + 4;
        int costPillW = font.width(costText) + 10;
        int statePillW = font.width(stateText) + 10;
        boolean pillsSideBySide = (costPillW + 5 + statePillW) <= contentW;

        int lineStep = font.lineHeight + LINE_GAP;
        int totalH = 2 + CARD_PAD_Y; // Top accent bar + top padding
        totalH += pillH + SECTION_GAP; // Header row: branch badge + tier chip
        totalH += Math.max(1, titleLines.size()) * lineStep + 3; // Title + divider
        if (!descLines.isEmpty()) {
            totalH += descLines.size() * lineStep + SECTION_GAP;
        }
        if (!extraLines.isEmpty()) {
            totalH += extraLines.size() * lineStep + SECTION_GAP;
        }
        totalH += pillsSideBySide ? (pillH + SECTION_GAP) : (pillH * 2 + 3 + SECTION_GAP);
        for (WrappedFooter wf : wrappedFooters) {
            totalH += wf.lines().size() * lineStep + 2;
        }
        totalH += CARD_PAD_Y - 1;

        UiRect cardRect = layout.solveTooltipRect(anchorX, anchorY, anchorRadiusPx, cardW, totalH);
        int drawY = cardRect.y() + Math.round(offsetY);
        int maxDrawY = Math.max(cardRect.y(), layout.screenHeight() - 4 - cardRect.height());
        if (drawY > maxDrawY) {
            drawY = maxDrawY;
        }
        UiRect finalRect = new UiRect(cardRect.x(), drawY, cardRect.width(), cardRect.height());

        boolean applyScale = Math.abs(scale - 1.0f) > 0.002f;
        if (applyScale) {
            float cx = finalRect.x() + finalRect.width() * 0.5f;
            float cy = finalRect.y() + finalRect.height() * 0.5f;
            gui.pose().pushMatrix();
            gui.pose().translate(cx, cy);
            gui.pose().scale(scale, scale);
            gui.pose().translate(-cx, -cy);
        }

        try {
            drawTooltipCardSurface(gui, finalRect, accentRgb, accentSecondaryRgb, state, modMissing, alpha);

            int sx0 = finalRect.x() + 1;
            int sy0 = finalRect.y() + 2;
            int sx1 = finalRect.right() - 1;
            int sy1 = finalRect.bottom() - 1;
            boolean scissored = sx1 > sx0 && sy1 > sy0;
            if (scissored) {
                gui.enableScissor(sx0, sy0, sx1, sy1);
            }
            try {
                int x = finalRect.x() + CARD_PAD_X;
                int y = finalRect.y() + 2 + CARD_PAD_Y;
                int innerW = Math.max(32, finalRect.width() - CARD_PAD_X * 2);

                // 1. Header chips row: Branch badge (left) + Tier chip (right)
                int tierRgb = HudPalette.tierRgb(node.tier());
                int tierChipW = Math.min(innerW / 2, font.width(tierText) + 10);
                int maxBranchW = Math.max(24, innerW - tierChipW - 5);
                String fittedBranch = HudText.ellipsize(font, branchBadgeText, maxBranchW - 14);
                int branchChipW = Math.min(maxBranchW, font.width(fittedBranch) + 14);

                drawChip(gui, font, x, y, branchChipW, pillH,
                        HudPalette.withAlpha(HudPalette.shadeRgb(accentRgb, 0.25f), 0.85f * alpha),
                        HudPalette.withAlpha(accentRgb, 0.72f * alpha),
                        fittedBranch,
                        HudPalette.withAlpha(HudPalette.tintTowardWhite(accentRgb, 0.65f), alpha),
                        true,
                        HudPalette.withAlpha(accentRgb, alpha));

                String fittedTier = HudText.ellipsize(font, tierText, tierChipW - 8);
                int tierX = finalRect.right() - CARD_PAD_X - tierChipW;
                drawChip(gui, font, tierX, y, tierChipW, pillH,
                        HudPalette.withAlpha(HudPalette.shadeRgb(tierRgb, 0.22f), 0.82f * alpha),
                        HudPalette.withAlpha(tierRgb, 0.68f * alpha),
                        fittedTier,
                        HudPalette.withAlpha(HudPalette.tintTowardWhite(tierRgb, 0.72f), alpha),
                        false,
                        0);
                y += pillH + SECTION_GAP;

                // 2. Skill title
                int titleColor = node.isNexus() || node.isKeystone()
                        ? HudPalette.scaleAlpha(HudPalette.TEXT_GOLD, alpha)
                        : HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, alpha);
                for (FormattedCharSequence line : titleLines) {
                    gui.text(font, line, x, y, titleColor, true);
                    y += lineStep;
                }

                // Thin divider
                gui.fill(x, y, x + innerW, y + 1, HudPalette.withAlpha(accentRgb, 0.35f * alpha));
                y += 4;

                // 3. Description + optional extra description
                int descColor = HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, alpha);
                for (FormattedCharSequence line : descLines) {
                    gui.text(font, line, x, y, descColor, false);
                    y += lineStep;
                }
                if (!descLines.isEmpty()) {
                    y += SECTION_GAP - 1;
                }
                int extraColor = HudPalette.scaleAlpha(HudPalette.TEXT_MUTED, alpha);
                for (FormattedCharSequence line : extraLines) {
                    gui.text(font, line, x, y, extraColor, false);
                    y += lineStep;
                }
                if (!extraLines.isEmpty()) {
                    y += SECTION_GAP - 1;
                }

                // 4. Cost pill + State pill
                int stateRgb = HudPalette.stateRgb(state, modMissing);
                int costRgb = effectiveCost == 0 ? HudPalette.ACCENT_EMERALD_RGB : HudPalette.ACCENT_GOLD_RGB;
                int clampedCostW = Math.min(innerW, costPillW);
                String fittedCost = HudText.ellipsize(font, costText, clampedCostW - 8);
                drawChip(gui, font, x, y, clampedCostW, pillH,
                        HudPalette.withAlpha(HudPalette.shadeRgb(costRgb, 0.22f), 0.84f * alpha),
                        HudPalette.withAlpha(costRgb, 0.65f * alpha),
                        fittedCost,
                        HudPalette.withAlpha(HudPalette.tintTowardWhite(costRgb, 0.72f), alpha),
                        false,
                        0);

                int stateX = pillsSideBySide ? (x + clampedCostW + 5) : x;
                int stateY = pillsSideBySide ? y : (y + pillH + 3);
                int maxStateW = pillsSideBySide ? Math.max(24, innerW - clampedCostW - 5) : innerW;
                int clampedStateW = Math.min(maxStateW, statePillW);
                String fittedState = HudText.ellipsize(font, stateText, clampedStateW - 8);
                drawChip(gui, font, stateX, stateY, clampedStateW, pillH,
                        HudPalette.withAlpha(HudPalette.shadeRgb(stateRgb, 0.24f), 0.88f * alpha),
                        HudPalette.withAlpha(stateRgb, 0.78f * alpha),
                        fittedState,
                        HudPalette.withAlpha(HudPalette.tintTowardWhite(stateRgb, 0.75f), alpha),
                        false,
                        0);
                y = stateY + pillH + SECTION_GAP;

                // 5. Prerequisite / bridge / unlock action footer
                for (WrappedFooter wf : wrappedFooters) {
                    int lineCol = HudPalette.scaleAlpha(wf.argb(), alpha);
                    for (FormattedCharSequence line : wf.lines()) {
                        gui.text(font, line, x, y, lineCol, false);
                        y += lineStep;
                    }
                    y += 1;
                }
            } finally {
                if (scissored) {
                    gui.disableScissor();
                }
            }
        } finally {
            if (applyScale) {
                gui.pose().popMatrix();
            }
        }
    }

    /** Renders a compact glassmorphic micro-tooltip for hovered branch pills or control dock buttons. */
    public void renderMicroTooltip(
            GuiGraphicsExtractor gui,
            Font font,
            HudLayout layout,
            String title,
            String subtitle,
            int anchorX,
            int anchorY,
            int accentRgb,
            float alpha) {
        if (gui == null || font == null || layout == null || title == null || title.isBlank()) {
            return;
        }
        float a = HudPalette.clamp01(alpha);
        if (a <= 0.02f) {
            return;
        }
        int padX = 7;
        int padY = 5;
        int maxW = Math.min(210, Math.max(88, layout.screenWidth() - 16));
        int titleW = font.width(title);
        List<FormattedCharSequence> subLines = (subtitle == null || subtitle.isBlank())
                ? List.of()
                : font.split(Component.literal(subtitle), maxW - padX * 2);

        int subMaxW = 0;
        for (FormattedCharSequence seq : subLines) {
            subMaxW = Math.max(subMaxW, font.width(seq));
        }
        int cardW = Math.min(maxW, Math.max(titleW, subMaxW) + padX * 2);
        int lineStep = font.lineHeight + 2;
        int cardH = padY * 2 + font.lineHeight + (subLines.isEmpty() ? 0 : (3 + subLines.size() * lineStep - 2));

        UiRect rect = layout.solveTooltipRect(anchorX, anchorY, 8, cardW, cardH);

        // Soft drop shadow
        gui.fill(rect.x() + 2, rect.y() + 2, rect.right() + 2, rect.bottom() + 2,
                HudPalette.withAlpha(0x000000, 0.45f * a));
        gui.fillGradient(rect.x(), rect.y(), rect.right(), rect.bottom(),
                HudPalette.scaleAlpha(HudPalette.TOOLTIP_BG_TOP, a),
                HudPalette.scaleAlpha(HudPalette.TOOLTIP_BG_BOTTOM, a));
        gui.fill(rect.x(), rect.y(), rect.right(), rect.y() + 1,
                HudPalette.withAlpha(accentRgb, 0.90f * a));
        gui.outline(rect.x(), rect.y(), rect.width(), rect.height(),
                HudPalette.withAlpha(accentRgb, 0.60f * a));

        int tx = rect.x() + padX;
        int ty = rect.y() + padY;
        String fittedTitle = HudText.ellipsize(font, title, Math.max(16, rect.width() - padX * 2));
        gui.text(font, fittedTitle, tx, ty, HudPalette.scaleAlpha(HudPalette.TEXT_PRIMARY, a), true);
        ty += font.lineHeight + 3;
        int subCol = HudPalette.scaleAlpha(HudPalette.TEXT_SECONDARY, a);
        for (FormattedCharSequence line : subLines) {
            if (ty + font.lineHeight > rect.bottom() - 2) {
                break;
            }
            gui.text(font, line, tx, ty, subCol, false);
            ty += lineStep;
        }
    }

    private static void drawTooltipCardSurface(
            GuiGraphicsExtractor gui,
            UiRect rect,
            int accentPrimaryRgb,
            int accentSecondaryRgb,
            SkillNodeState state,
            boolean modMissing,
            float alpha) {
        // Soft drop shadow
        gui.fill(rect.x() + 2, rect.y() + 3, rect.right() + 2, rect.bottom() + 3,
                HudPalette.withAlpha(0x000000, 0.50f * alpha));

        // Translucent obsidian-indigo glass backdrop
        gui.fillGradient(
                rect.x(),
                rect.y(),
                rect.right(),
                rect.bottom(),
                HudPalette.scaleAlpha(HudPalette.TOOLTIP_BG_TOP, alpha),
                HudPalette.scaleAlpha(HudPalette.TOOLTIP_BG_BOTTOM, alpha));

        // Subtle glass sheen across upper quarter
        int sheenH = Math.max(6, rect.height() / 4);
        gui.fillGradient(
                rect.x() + 1,
                rect.y() + 2,
                rect.right() - 1,
                Math.min(rect.bottom() - 1, rect.y() + 2 + sheenH),
                HudPalette.scaleAlpha(HudPalette.PANEL_SHEEN_TOP, alpha),
                HudPalette.PANEL_SHEEN_BOTTOM);

        // Top 2px accent bar (split dual-color for cross-branch bridges)
        int midX = rect.x() + rect.width() / 2;
        gui.fill(rect.x(), rect.y(), midX, rect.y() + 2, HudPalette.withAlpha(accentPrimaryRgb, 0.95f * alpha));
        gui.fill(midX, rect.y(), rect.right(), rect.y() + 2, HudPalette.withAlpha(accentSecondaryRgb, 0.95f * alpha));

        // Outer crisp border tinted by state/accent
        int borderRgb = (state == SkillNodeState.AFFORDABLE || state == SkillNodeState.UNLOCKED || modMissing)
                ? HudPalette.stateRgb(state, modMissing)
                : accentPrimaryRgb;
        gui.outline(rect.x(), rect.y(), rect.width(), rect.height(),
                HudPalette.withAlpha(borderRgb, 0.68f * alpha));
    }

    private static void drawChip(
            GuiGraphicsExtractor gui,
            Font font,
            int x,
            int y,
            int w,
            int h,
            int bgArgb,
            int borderArgb,
            String text,
            int textArgb,
            boolean withDot,
            int dotArgb) {
        if (w <= 2 || h <= 2) {
            return;
        }
        gui.fill(x, y, x + w, y + h, bgArgb);
        gui.outline(x, y, w, h, borderArgb);
        int textX = x + 4;
        if (withDot) {
            int dotY = y + (h - 4) / 2;
            gui.fill(x + 4, dotY, x + 8, dotY + 4, dotArgb);
            textX = x + 10;
        }
        int textY = y + Math.max(1, (h - font.lineHeight) / 2);
        gui.text(font, text, textX, textY, textArgb, false);
    }

    private static List<FooterLine> buildFooterLines(
            NodeMeta node,
            SkillNodeState state,
            boolean modMissing,
            int cost,
            int reqSpent,
            SkillsStateSnapshot snapshot) {
        List<FooterLine> lines = new ArrayList<>(3);
        if (modMissing) {
            lines.add(new FooterLine(
                    HudText.tr("oalgocraft.skills_ui.state_excluded", "Excluded") + " (Optional mod absent)",
                    HudPalette.TEXT_CRIMSON));
            return lines;
        }
        if (node.isBridge() && state != SkillNodeState.UNLOCKED) {
            lines.add(new FooterLine(
                    HudText.tr(HudText.KEY_TOOLTIP_BRIDGE_HINT,
                            "Outer Star-Ring bridge: unlockable from either connected branch."),
                    HudPalette.TEXT_SECONDARY));
        }

        switch (state) {
            case UNLOCKED -> lines.add(new FooterLine(
                    HudText.tr(HudText.KEY_TOOLTIP_ALREADY_UNLOCKED, "Skill active"),
                    HudPalette.TEXT_EMERALD));
            case AFFORDABLE -> lines.add(new FooterLine(
                    HudText.tr(HudText.KEY_TOOLTIP_CLICK_UNLOCK, "Click to unlock") + " [Click / Enter]",
                    HudPalette.TEXT_GOLD));
            case AVAILABLE -> {
                if (reqSpent > snapshot.spentPoints()) {
                    lines.add(new FooterLine(
                            HudText.tr(HudText.KEY_TOOLTIP_REQUIRES_SPENT, "Requires %d spent points", reqSpent),
                            HudPalette.TEXT_WARM));
                }
                if (cost > snapshot.pointsAvailable()) {
                    lines.add(new FooterLine(
                            HudText.tr(HudText.KEY_TOOLTIP_NOT_ENOUGH_POINTS, "Not enough available points."),
                            HudPalette.TEXT_CRIMSON));
                }
            }
            case EXCLUDED -> lines.add(new FooterLine(
                    HudText.stateLabel(SkillNodeState.EXCLUDED, false),
                    HudPalette.TEXT_CRIMSON));
            case LOCKED -> {
                lines.add(new FooterLine(
                        HudText.tr(HudText.KEY_TOOLTIP_LOCKED_HINT, "Unlock an adjacent star first."),
                        HudPalette.TEXT_MUTED));
                if (reqSpent > snapshot.spentPoints()) {
                    lines.add(new FooterLine(
                            HudText.tr(HudText.KEY_TOOLTIP_REQUIRES_SPENT, "Requires %d spent points", reqSpent),
                            HudPalette.TEXT_WARM));
                }
            }
        }
        return lines;
    }

    private record FooterLine(String text, int argb) {}

    private record WrappedFooter(List<FormattedCharSequence> lines, int argb) {}
}
