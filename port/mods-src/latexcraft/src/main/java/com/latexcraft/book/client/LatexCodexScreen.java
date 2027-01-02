package com.latexcraft.book.client;

import com.latexcraft.ModIds;
import com.latexcraft.book.LatexCodexData;
import com.latexcraft.book.LatexCodexData.Chapter;
import com.latexcraft.book.LatexCodexData.PageSpec;
import com.latexcraft.book.LatexCodexData.RecipeGrid;
import com.latexcraft.book.LatexCodexData.Spread;
import com.latexcraft.v3.client.ui.LatexUiKit;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.util.FormattedCharSequence;
import net.minecraft.util.Util;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * Interactive double-page illustrated guidebook screen for The Latex Codex
 * ({@code latexcraft:latex_codex}) on MC 26.4 ({@link GuiGraphicsExtractor}).
 */
public class LatexCodexScreen extends Screen {
    public static final Identifier TEXTURE = ModIds.id("textures/gui/latex_codex.png");

    private static final int TEX_SIZE = 512;
    private static final int BOOK_W = 356;
    private static final int BOOK_H = 232;

    // Inner text page margins inside the 356x232 tome
    private static final int LEFT_PAGE_X = 20;
    private static final int RIGHT_PAGE_X = 191;
    private static final int PAGE_CONTENT_W = 146;
    private static final int TITLE_Y = 17;
    private static final int BODY_Y = 35;
    private static final int TIP_Y = 175;
    private static final int TIP_W = 146;
    private static final int TIP_H = 32;

    // Symmetric 9-left / 9-right dual-spine chapter bookmark tabs (Chapters I-IX left: 13..219, X-XVIII right: 13..219 <= 232)
    private static final int LEFT_TAB_COUNT = 9;
    private static final int TAB_Y_START = 13;
    private static final int TAB_STEP = 23;
    private static final int TAB_H = 22;
    private static final int TAB_IDLE_W = 26;
    private static final int TAB_HOVER_W = 28;
    private static final int TAB_ACTIVE_W = 30;

    // Interactive Table of Contents rows on Spread 0 right page (18 rows at 9px >= font.lineHeight: 33..195, tip bar: 196..207)
    public static final int TOC_ROW_START_Y = 33;
    public static final int TOC_ROW_STEP = 9;
    public static final int TOC_TIP_Y = 196;
    public static final int TOC_TIP_H = 11;

    // Crafting grid atlas coordinates (134x62)
    private static final int GRID_U = 0;
    private static final int GRID_V = 290;
    private static final int GRID_W = 134;
    private static final int GRID_H = 62;
    private static final int GRID_Y = 111;

    // Showcase strip atlas coordinates (146x30)
    private static final int STRIP_U = 0;
    private static final int STRIP_V = 360;
    private static final int STRIP_W = 146;
    private static final int STRIP_H = 30;
    private static final int STRIP_Y = 140;

    // Tip card atlas coordinates (146x32)
    private static final int TIP_U = 0;
    private static final int TIP_V = 396;

    // Nav button coordinates relative to (bookX, bookY)
    private static final int PREV_X = 20;
    private static final int PREV_Y = 209;
    private static final int PREV_W = 22;
    private static final int NEXT_X = 315;
    private static final int NEXT_Y = 209;
    private static final int NEXT_W = 22;
    private static final int HOME_X = 169;
    private static final int HOME_Y = 209;
    private static final int HOME_W = 18;
    private static final int CLOSE_X = 336;
    private static final int CLOSE_Y = 13;
    private static final int CLOSE_W = 14;
    private static final int NAV_H = 14;

    // Colors
    private static final int COL_BODY = 0xFFD4DAE8;
    private static final int COL_SUBTLE = 0xFFA4AEC6;
    private static final int COL_TIP_TEXT = 0xFFE9DCE8;
    private static final int COL_ARROW_SHEEN = 0xD8FFD8EC;

    // Persists current spread during the player session
    private static int lastSpread = 0;

    private int spreadIndex;
    private int bookX;
    private int bookY;

    private final Map<String, ItemStack> itemCache = new HashMap<>();

    public LatexCodexScreen() {
        super(Component.translatable("gui.latexcraft.codex.title"));
        this.spreadIndex = LatexCodexData.clampSpread(lastSpread);
    }

    @Override
    protected void init() {
        // Symmetrically center so both left & right bookmark spines stay balanced on compact viewports
        this.bookX = Math.max(0, (this.width - BOOK_W) / 2);
        this.bookY = Math.max(0, (this.height - BOOK_H) / 2);
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor graphics) {
        // Translucent obsidian studio scrim behind the open tome
        graphics.fill(0, 0, this.width, this.height, 0x9E07080D);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();
        long nowMs = Util.getMillis();

        Spread spread = LatexCodexData.spreads().get(this.spreadIndex);
        Chapter activeChapter = LatexCodexData.chapterById(spread.chapterId());
        int accent = 0xFF000000 | activeChapter.accentRgb();

        ItemStack hoveredStack = ItemStack.EMPTY;
        List<Component> hoveredText = null;

        // 1. Symmetric 9-left / 9-right dual-spine chapter bookmark tabs (Chapters I-IX left, X-XVIII right)
        List<Chapter> chapters = LatexCodexData.chapters();
        for (int i = 0; i < chapters.size(); i++) {
            Chapter ch = chapters.get(i);
            boolean isActive = ch.id().equals(activeChapter.id());
            boolean isRightSide = i >= LEFT_TAB_COUNT;
            int row = isRightSide ? (i - LEFT_TAB_COUNT) : i;
            int ty = this.bookY + TAB_Y_START + row * TAB_STEP;
            int rawW = isActive ? TAB_ACTIVE_W : TAB_IDLE_W;
            boolean isHover;
            int w;
            int drawX;
            int chCol = 0xFF000000 | ch.accentRgb();

            if (!isRightSide) {
                int tx = this.bookX - (rawW - 4);
                isHover = isInside(mouseX, mouseY, tx - 2, ty, rawW + 2, TAB_H);
                int u = isActive ? 64 : (isHover ? 32 : 0);
                w = isActive ? TAB_ACTIVE_W : (isHover ? TAB_HOVER_W : TAB_IDLE_W);
                drawX = this.bookX - (w - 4);

                graphics.blit(GuiPipeline.TEXTURED, TEXTURE, drawX, ty, u, 240, w, TAB_H, TEX_SIZE, TEX_SIZE);
                graphics.fill(drawX + 2, ty + 3, drawX + 4, ty + TAB_H - 3, chCol);
                if (isActive || isHover) {
                    graphics.fill(drawX + 4, ty + 3, drawX + 5, ty + TAB_H - 3, (0x66000000) | ch.accentRgb());
                }
                ItemStack icon = resolveItemStack(ch.iconItemId());
                if (!icon.isEmpty()) {
                    graphics.item(icon, drawX + (isActive ? 7 : 6), ty + 3);
                }
            } else {
                int tx = this.bookX + BOOK_W - 4;
                isHover = isInside(mouseX, mouseY, tx, ty, rawW + 2, TAB_H);
                drawX = tx;

                // Crisp V3 textured beveled right-spine bookmark tab matching left spine geometry
                LatexUiKit.drawRightCodexTab(graphics, drawX, ty, isHover, isActive, ch.accentRgb());
                ItemStack icon = resolveItemStack(ch.iconItemId());
                if (!icon.isEmpty()) {
                    graphics.item(icon, drawX + (isActive ? 7 : 6), ty + 3);
                }
            }

            if (isHover) {
                hoveredText = List.of(
                        Component.translatable(ch.titleKey()).withStyle(ChatFormatting.WHITE),
                        Component.translatable(ch.subtitleKey()).withStyle(ChatFormatting.GRAY)
                );
            }
        }

        // 2. Main open double-page tome spread (356x232)
        graphics.blit(GuiPipeline.TEXTURED, TEXTURE, this.bookX, this.bookY, 0, 0, BOOK_W, BOOK_H, TEX_SIZE, TEX_SIZE);

        // Subtle chapter accent highlight over the left/right header rules
        graphics.fill(this.bookX + LEFT_PAGE_X + 1, this.bookY + 30, this.bookX + LEFT_PAGE_X + 34, this.bookY + 31, accent);
        graphics.fill(this.bookX + RIGHT_PAGE_X + 1, this.bookY + 30, this.bookX + RIGHT_PAGE_X + 34, this.bookY + 31, accent);

        // 3. Render Left & Right pages
        PageHoverResult leftHover = drawPage(graphics, spread.left(), activeChapter, this.bookX + LEFT_PAGE_X, this.bookY, mouseX, mouseY, nowMs, false);
        if (!leftHover.stack.isEmpty()) {
            hoveredStack = leftHover.stack;
        }
        if (leftHover.tooltip != null) {
            hoveredText = leftHover.tooltip;
        }
        PageHoverResult rightHover = drawRightPage(graphics, spread.right(), activeChapter, this.bookX + RIGHT_PAGE_X, this.bookY, mouseX, mouseY, nowMs);
        if (!rightHover.stack.isEmpty()) {
            hoveredStack = rightHover.stack;
        }
        if (rightHover.tooltip != null) {
            hoveredText = rightHover.tooltip;
        }

        // 4. Footer & navigation buttons
        boolean canPrev = this.spreadIndex > 0;
        boolean canNext = this.spreadIndex < LatexCodexData.spreadCount() - 1;

        boolean prevHover = canPrev && isInside(mouseX, mouseY, this.bookX + PREV_X, this.bookY + PREV_Y, PREV_W, NAV_H);
        boolean nextHover = canNext && isInside(mouseX, mouseY, this.bookX + NEXT_X, this.bookY + NEXT_Y, NEXT_W, NAV_H);
        boolean homeHover = isInside(mouseX, mouseY, this.bookX + HOME_X, this.bookY + HOME_Y, HOME_W, NAV_H);
        boolean closeHover = isInside(mouseX, mouseY, this.bookX + CLOSE_X, this.bookY + CLOSE_Y, CLOSE_W, NAV_H);

        if (canPrev) {
            graphics.blit(GuiPipeline.TEXTURED, TEXTURE, this.bookX + PREV_X, this.bookY + PREV_Y, prevHover ? 24 : 0, 268, PREV_W, NAV_H, TEX_SIZE, TEX_SIZE);
        } else {
            graphics.fill(this.bookX + PREV_X, this.bookY + PREV_Y, this.bookX + PREV_X + PREV_W, this.bookY + PREV_Y + NAV_H, 0x3310131C);
        }
        if (canNext) {
            graphics.blit(GuiPipeline.TEXTURED, TEXTURE, this.bookX + NEXT_X, this.bookY + NEXT_Y, nextHover ? 72 : 48, 268, NEXT_W, NAV_H, TEX_SIZE, TEX_SIZE);
        } else {
            graphics.fill(this.bookX + NEXT_X, this.bookY + NEXT_Y, this.bookX + NEXT_X + NEXT_W, this.bookY + NEXT_Y + NAV_H, 0x3310131C);
        }
        graphics.blit(GuiPipeline.TEXTURED, TEXTURE, this.bookX + HOME_X, this.bookY + HOME_Y, homeHover ? 116 : 96, 268, HOME_W, NAV_H, TEX_SIZE, TEX_SIZE);
        graphics.blit(GuiPipeline.TEXTURED, TEXTURE, this.bookX + CLOSE_X, this.bookY + CLOSE_Y, closeHover ? 152 : 136, 268, CLOSE_W, NAV_H, TEX_SIZE, TEX_SIZE);

        int pLeft = this.spreadIndex * 2 + 1;
        int pRight = pLeft + 1;
        int pTotal = LatexCodexData.spreadCount() * 2;
        Component pageLabel = Component.translatable("gui.latexcraft.codex.page_range", pLeft, pRight, pTotal);
        graphics.centeredText(this.font, pageLabel, this.bookX + LEFT_PAGE_X + PAGE_CONTENT_W / 2 + 8, this.bookY + 212, COL_SUBTLE);

        Component chBadge = Component.translatable("gui.latexcraft.codex.chapter_badge",
                LatexCodexData.chapterNumber(activeChapter), LatexCodexData.chapters().size());
        graphics.centeredText(this.font, chBadge, this.bookX + RIGHT_PAGE_X + PAGE_CONTENT_W / 2 - 8, this.bookY + 212, accent);

        if (prevHover) {
            hoveredText = List.of(Component.translatable("gui.latexcraft.codex.prev"));
        } else if (nextHover) {
            hoveredText = List.of(Component.translatable("gui.latexcraft.codex.next"));
        } else if (homeHover) {
            hoveredText = List.of(Component.translatable("gui.latexcraft.codex.home"));
        } else if (closeHover) {
            hoveredText = List.of(Component.translatable("gui.latexcraft.codex.close"));
        }

        // 5. Render native MC tooltips last so they float cleanly above everything
        if (!hoveredStack.isEmpty()) {
            graphics.setTooltipForNextFrame(this.font, hoveredStack, mouseX, mouseY);
        } else if (hoveredText != null && !hoveredText.isEmpty()) {
            graphics.setComponentTooltipForNextFrame(this.font, hoveredText, mouseX, mouseY);
        }
    }

    private PageHoverResult drawPage(
            GuiGraphicsExtractor g,
            PageSpec page,
            Chapter chapter,
            int px,
            int py,
            int mouseX,
            int mouseY,
            long nowMs,
            boolean isRightPage
    ) {
        int accent = 0xFF000000 | chapter.accentRgb();
        ItemStack hovered = ItemStack.EMPTY;
        List<Component> hoverTip = null;

        // Title clamped strictly inside page margin (right page keeps clearance before Close X at x=336)
        int titleMaxW = isRightPage ? (CLOSE_X - RIGHT_PAGE_X - 4) : (PAGE_CONTENT_W - 2);
        Component titleComp = Component.translatable(page.titleKey());
        boolean titleClipped = LatexUiKit.drawEllipsizedText(g, this.font, titleComp, px + 1, py + TITLE_Y, titleMaxW, accent);
        if (titleClipped && isInside(mouseX, mouseY, px + 1, py + TITLE_Y, titleMaxW, 10)) {
            hoverTip = List.of(titleComp.copy().withStyle(ChatFormatting.WHITE));
        }

        // Wrapped body copy strictly bounded above recipe / strip / tip card
        int maxBodyBottom = page.recipe() != null ? (py + GRID_Y - 11)
                : (!page.showcaseItems().isEmpty() ? (py + STRIP_Y - 4) : (py + TIP_Y - 5));
        List<FormattedCharSequence> lines = this.font.split(Component.translatable(page.bodyKey()), PAGE_CONTENT_W - 2);
        int lineStep = lines.size() > 7 ? 8 : 9;
        int ly = py + BODY_Y;
        for (FormattedCharSequence line : lines) {
            if (ly + lineStep > maxBodyBottom) {
                break;
            }
            g.text(this.font, line, px + 1, ly, COL_BODY, false);
            ly += lineStep;
        }

        // Interactive 3x3 crafting grid
        if (page.recipe() != null) {
            ItemStack rh = drawRecipeGrid(g, page.recipe(), px + 6, py + GRID_Y, mouseX, mouseY, nowMs);
            if (!rh.isEmpty()) {
                hovered = rh;
            }
            LatexUiKit.drawEllipsizedText(
                    g, this.font, Component.translatable(page.recipe().labelKey()),
                    px + 6, py + GRID_Y - 10, PAGE_CONTENT_W - 8, COL_SUBTLE);
        } else if (!page.showcaseItems().isEmpty()) {
            ItemStack sh = drawShowcaseStrip(g, page.showcaseItems(), px, py + STRIP_Y, mouseX, mouseY);
            if (!sh.isEmpty()) {
                hovered = sh;
            }
        }

        // Styled studio tip card
        if (page.tipKey() != null && !page.tipKey().isBlank()) {
            drawTipCard(g, page.tipKey(), chapter.accentRgb(), px, py + TIP_Y);
        }

        return new PageHoverResult(hovered, hoverTip);
    }

    private PageHoverResult drawRightPage(
            GuiGraphicsExtractor g,
            PageSpec page,
            Chapter chapter,
            int px,
            int py,
            int mouseX,
            int mouseY,
            long nowMs
    ) {
        if (!page.interactiveToc()) {
            return drawPage(g, page, chapter, px, py, mouseX, mouseY, nowMs, true);
        }

        int accent = 0xFF000000 | chapter.accentRgb();
        int titleMaxW = CLOSE_X - RIGHT_PAGE_X - 4;
        LatexUiKit.drawEllipsizedText(g, this.font, Component.translatable(page.titleKey()), px + 1, py + TITLE_Y, titleMaxW, accent);

        List<Component> hoverTip = null;
        List<Chapter> chapters = LatexCodexData.chapters();
        int rowStartY = py + TOC_ROW_START_Y;
        int rowStep = TOC_ROW_STEP;
        if (chapters.size() <= 13) {
            List<FormattedCharSequence> intro = this.font.split(Component.translatable(page.bodyKey()), PAGE_CONTENT_W - 2);
            if (!intro.isEmpty()) {
                g.text(this.font, intro.getFirst(), px + 1, py + BODY_Y, COL_SUBTLE, false);
            }
        }
        int tocLabelMaxW = PAGE_CONTENT_W - 12;
        for (int i = 0; i < chapters.size(); i++) {
            Chapter ch = chapters.get(i);
            int ry = rowStartY + i * rowStep;
            boolean isHover = isInside(mouseX, mouseY, px, ry, PAGE_CONTENT_W, rowStep);
            int chCol = 0xFF000000 | ch.accentRgb();

            if (isHover) {
                g.fill(px, ry, px + PAGE_CONTENT_W, ry + rowStep, 0xFF2E354B);
                g.fill(px, ry, px + 5, ry + rowStep, chCol);
                g.fill(px + PAGE_CONTENT_W - 2, ry, px + PAGE_CONTENT_W, ry + rowStep, chCol);
                hoverTip = List.of(
                        Component.translatable(ch.titleKey()).withStyle(ChatFormatting.WHITE),
                        Component.translatable(ch.subtitleKey()).withStyle(ChatFormatting.GRAY),
                        Component.translatable("gui.latexcraft.codex.toc_hint").withStyle(ChatFormatting.LIGHT_PURPLE)
                );
            } else {
                g.fill(px, ry, px + PAGE_CONTENT_W, ry + rowStep, (i % 2 == 0) ? 0x66151824 : 0x33151824);
                g.fill(px + 2, ry + 1, px + 5, ry + rowStep - 1, chCol);
            }
            LatexUiKit.drawEllipsizedText(
                    g, this.font, Component.translatable(ch.titleKey()),
                    px + 9, ry + 1, tocLabelMaxW, isHover ? 0xFFFFFFFF : COL_BODY);
        }

        if (page.tipKey() != null && !page.tipKey().isBlank()) {
            drawCompactTipCard(g, page.tipKey(), chapter.accentRgb(), px, py + TOC_TIP_Y);
            if (isInside(mouseX, mouseY, px, py + TOC_TIP_Y, TIP_W, TOC_TIP_H)) {
                hoverTip = List.of(Component.translatable(page.tipKey()).withStyle(ChatFormatting.LIGHT_PURPLE));
            }
        }
        return new PageHoverResult(ItemStack.EMPTY, hoverTip);
    }

    private ItemStack drawRecipeGrid(
            GuiGraphicsExtractor g,
            RecipeGrid recipe,
            int gx,
            int gy,
            int mouseX,
            int mouseY,
            long nowMs
    ) {
        g.blit(GuiPipeline.TEXTURED, TEXTURE, gx, gy, GRID_U, GRID_V, GRID_W, GRID_H, TEX_SIZE, TEX_SIZE);

        // Animated glossy sheen pulsing along the magenta curing arrow (63, 25, 26, 12)
        int pulseX = (int) ((nowMs / 85L) % 16L);
        int px0 = gx + 63 + pulseX;
        g.fill(px0, gy + 29, Math.min(gx + 79, px0 + 3), gy + 30, COL_ARROW_SHEEN);

        ItemStack hovered = ItemStack.EMPTY;
        List<String> slots = recipe.slots9();
        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 3; col++) {
                String id = slots.get(row * 3 + col);
                if (id == null || id.isBlank()) {
                    continue;
                }
                int ix = gx + 5 + col * 18;
                int iy = gy + 5 + row * 18;
                ItemStack stack = resolveItemStack(id);
                if (!stack.isEmpty()) {
                    g.item(stack, ix, iy);
                    if (isInside(mouseX, mouseY, ix - 1, iy - 1, 18, 18)) {
                        g.fill(ix - 1, iy - 1, ix + 17, iy + 17, 0x33FFFFFF);
                        hovered = stack;
                    }
                }
            }
        }

        // Result pedestal socket at (97+6, 17+6) = (103, 23)
        int rx = gx + 103;
        int ry = gy + 23;
        ItemStack result = resolveItemStack(recipe.resultItemId());
        if (!result.isEmpty()) {
            ItemStack disp = recipe.resultCount() > 1 ? result.copyWithCount(recipe.resultCount()) : result;
            g.item(disp, rx, ry);
            if (recipe.resultCount() > 1) {
                g.itemDecorations(this.font, disp, rx, ry);
            }
            if (isInside(mouseX, mouseY, rx - 3, ry - 3, 22, 22)) {
                g.fill(rx - 2, ry - 2, rx + 18, ry + 18, 0x33FFD6EC);
                hovered = disp;
            }
        }
        return hovered;
    }

    private ItemStack drawShowcaseStrip(
            GuiGraphicsExtractor g,
            List<String> itemIds,
            int sx,
            int sy,
            int mouseX,
            int mouseY
    ) {
        g.blit(GuiPipeline.TEXTURED, TEXTURE, sx, sy, STRIP_U, STRIP_V, STRIP_W, STRIP_H, TEX_SIZE, TEX_SIZE);
        int count = Math.min(6, itemIds.size());
        if (count == 0) {
            return ItemStack.EMPTY;
        }
        int step = Math.min(22, (STRIP_W - 10) / count);
        int totalW = (count - 1) * step + 16;
        int startX = sx + (STRIP_W - totalW) / 2;
        int iy = sy + 7;

        ItemStack hovered = ItemStack.EMPTY;
        for (int i = 0; i < count; i++) {
            int ix = startX + i * step;
            boolean hov = isInside(mouseX, mouseY, ix - 2, iy - 2, 20, 20);
            g.fill(ix - 1, iy - 1, ix + 17, iy + 17, hov ? 0xFF343B52 : 0xFF10131C);
            g.outline(ix - 1, iy - 1, 18, 18, hov ? 0xFFD63E88 : 0xFF3E465E);
            ItemStack st = resolveItemStack(itemIds.get(i));
            if (!st.isEmpty()) {
                g.item(st, ix, iy);
                if (hov) {
                    hovered = st;
                }
            }
        }
        return hovered;
    }

    private void drawTipCard(GuiGraphicsExtractor g, String tipKey, int accentRgb, int tx, int ty) {
        g.blit(GuiPipeline.TEXTURED, TEXTURE, tx, ty, TIP_U, TIP_V, TIP_W, TIP_H, TEX_SIZE, TEX_SIZE);
        g.fill(tx + 1, ty + 1, tx + 3, ty + TIP_H - 1, 0xFF000000 | accentRgb);
        List<FormattedCharSequence> lines = this.font.split(Component.translatable(tipKey), TIP_W - 12);
        int step = lines.size() > 2 ? 8 : 9;
        int totalH = Math.min(3, lines.size()) * step;
        int ly = ty + Math.max(4, (TIP_H - totalH) / 2);
        for (int i = 0; i < Math.min(3, lines.size()); i++) {
            g.text(this.font, lines.get(i), tx + 7, ly, COL_TIP_TEXT, false);
            ly += step;
        }
    }

    private void drawCompactTipCard(GuiGraphicsExtractor g, String tipKey, int accentRgb, int tx, int ty) {
        g.fill(tx, ty, tx + TIP_W, ty + TOC_TIP_H, 0xCC121520);
        g.outline(tx, ty, TIP_W, TOC_TIP_H, 0xFF343B50);
        g.fill(tx + 1, ty + 1, tx + 3, ty + TOC_TIP_H - 1, 0xFF000000 | accentRgb);
        Component tip = Component.translatable(tipKey);
        int maxTextW = TIP_W - 10;
        String text = tip.getString();
        if (this.font.width(text) > maxTextW) {
            int ellipsisW = this.font.width("...");
            text = this.font.plainSubstrByWidth(text, Math.max(0, maxTextW - ellipsisW)) + "...";
        }
        g.text(this.font, text, tx + 6, ty + 2, COL_TIP_TEXT, false);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean isDoubleClick) {
        if (!event.isLeftMouse()) {
            return super.mouseClicked(event, isDoubleClick);
        }
        double mx = event.x();
        double my = event.y();

        // 1. Symmetric 9-left / 9-right bookmark tabs (Chapters I-IX left spine, X-XVIII right spine)
        List<Chapter> chapters = LatexCodexData.chapters();
        for (int i = 0; i < chapters.size(); i++) {
            Chapter ch = chapters.get(i);
            boolean isRightSide = i >= LEFT_TAB_COUNT;
            int row = isRightSide ? (i - LEFT_TAB_COUNT) : i;
            int ty = this.bookY + TAB_Y_START + row * TAB_STEP;
            boolean hit = !isRightSide
                    ? isInside(mx, my, this.bookX - TAB_ACTIVE_W, ty, TAB_ACTIVE_W + 4, TAB_H)
                    : isInside(mx, my, this.bookX + BOOK_W - 4, ty, TAB_ACTIVE_W + 4, TAB_H);
            if (hit) {
                jumpToSpread(ch.firstSpreadIndex(), true);
                return true;
            }
        }

        // 2. Nav buttons
        if (isInside(mx, my, this.bookX + PREV_X, this.bookY + PREV_Y, PREV_W, NAV_H)) {
            if (this.spreadIndex > 0) {
                jumpToSpread(LatexCodexData.prevSpread(this.spreadIndex), false);
            }
            return true;
        }
        if (isInside(mx, my, this.bookX + NEXT_X, this.bookY + NEXT_Y, NEXT_W, NAV_H)) {
            if (this.spreadIndex < LatexCodexData.spreadCount() - 1) {
                jumpToSpread(LatexCodexData.nextSpread(this.spreadIndex), false);
            }
            return true;
        }
        if (isInside(mx, my, this.bookX + HOME_X, this.bookY + HOME_Y, HOME_W, NAV_H)) {
            jumpToSpread(0, true);
            return true;
        }
        if (isInside(mx, my, this.bookX + CLOSE_X, this.bookY + CLOSE_Y, CLOSE_W, NAV_H)) {
            playClick();
            this.onClose();
            return true;
        }

        // 3. Interactive Table of Contents on Spread 0 right page
        Spread spread = LatexCodexData.spreads().get(this.spreadIndex);
        if (spread.right().interactiveToc()) {
            int px = this.bookX + RIGHT_PAGE_X;
            int rowStartY = this.bookY + TOC_ROW_START_Y;
            int rowStep = TOC_ROW_STEP;
            for (int i = 0; i < chapters.size(); i++) {
                int ry = rowStartY + i * rowStep;
                if (isInside(mx, my, px, ry, PAGE_CONTENT_W, rowStep)) {
                    jumpToSpread(chapters.get(i).firstSpreadIndex(), true);
                    return true;
                }
            }
        }

        return super.mouseClicked(event, isDoubleClick);
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double scrollX, double scrollY) {
        if (scrollY > 0.05) {
            if (this.spreadIndex > 0) {
                jumpToSpread(LatexCodexData.prevSpread(this.spreadIndex), false);
            }
            return true;
        }
        if (scrollY < -0.05) {
            if (this.spreadIndex < LatexCodexData.spreadCount() - 1) {
                jumpToSpread(LatexCodexData.nextSpread(this.spreadIndex), false);
            }
            return true;
        }
        return super.mouseScrolled(mouseX, mouseY, scrollX, scrollY);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        // GLFW: Left=263, Right=262, A=65, D=68, Home=268, Esc=256
        if (key == 263 || key == 65) {
            if (this.spreadIndex > 0) {
                jumpToSpread(LatexCodexData.prevSpread(this.spreadIndex), false);
            }
            return true;
        }
        if (key == 262 || key == 68) {
            if (this.spreadIndex < LatexCodexData.spreadCount() - 1) {
                jumpToSpread(LatexCodexData.nextSpread(this.spreadIndex), false);
            }
            return true;
        }
        if (key == 268) {
            jumpToSpread(0, true);
            return true;
        }
        if (key == 256) {
            this.onClose();
            return true;
        }
        return super.keyPressed(event);
    }

    private void jumpToSpread(int target, boolean isTabClick) {
        int clamped = LatexCodexData.clampSpread(target);
        if (clamped == this.spreadIndex && !isTabClick) {
            return;
        }
        this.spreadIndex = clamped;
        lastSpread = clamped;
        Minecraft.getInstance().getSoundManager().play(
                SimpleSoundInstance.forUI(
                        SoundEvents.BOOK_PAGE_TURN,
                        isTabClick ? 1.12F : (0.94F + (clamped % 3) * 0.05F),
                        0.75F
                )
        );
    }

    private static void playClick() {
        Minecraft.getInstance().getSoundManager().play(
                SimpleSoundInstance.forUI(SoundEvents.UI_BUTTON_CLICK, 1.0F, 0.55F)
        );
    }

    private ItemStack resolveItemStack(String itemId) {
        return this.itemCache.computeIfAbsent(itemId, key -> {
            Identifier id = Identifier.tryParse(key);
            if (id == null) {
                return ItemStack.EMPTY;
            }
            Item item = BuiltInRegistries.ITEM.getOptional(id).orElse(Items.AIR);
            return item == Items.AIR ? ItemStack.EMPTY : new ItemStack(item);
        });
    }

    private static boolean isInside(double mx, double my, int x, int y, int w, int h) {
        return mx >= x && mx < x + w && my >= y && my < y + h;
    }

    private record PageHoverResult(ItemStack stack, List<Component> tooltip) {}
}
