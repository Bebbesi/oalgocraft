package com.latexcraft.v3.machine.synthesis.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.synthesis.BioResinSynthesizerMenu;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import com.latexcraft.v3.machine.synthesis.SynthesisMath;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Glowing cyan-black reactor GUI screen for the <strong>Bioluminescent Resin Synthesizer</strong>
 * ({@code textures/gui/bio_synthesizer_gui.png}).
 */
public class BioResinSynthesizerScreen extends AbstractContainerScreen<BioResinSynthesizerMenu> {
    public static final Identifier TEXTURE = SynthesisIdsV3.id("textures/gui/bio_synthesizer_gui.png");

    private static final int TEX_W = 256;
    private static final int TEX_H = 256;

    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 18;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 18;
    public static final int TANK_Y = 18;
    public static final int TANK_W = 16;
    public static final int TANK_H = 52;

    public static final int FLAME_X = 57;
    public static final int FLAME_Y = 39;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 88;
    public static final int ARROW_Y = 28;
    public static final int ARROW_W = 28;
    public static final int ARROW_H = 12;

    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;
    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;
    private static final int TANK_U = 176;
    private static final int TANK_V = 30;
    private static final int TANK_REPEAT_H = 40;
    private static final int TANK_RIPPLE_PERIOD = 10;
    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;

    private static final int COL_TITLE = 0xFF7CF7FF;
    private static final int COL_LABEL = 0xFF8CB4C2;
    private static final int COL_STATUS = 0xFF52E5F5;

    public BioResinSynthesizerScreen(BioResinSynthesizerMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 38;
        this.titleLabelY = 5;
        this.inventoryLabelX = 8;
        this.inventoryLabelY = 74;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor g) {
        super.extractBackground(g);
        int x = this.leftPos;
        int y = this.topPos;
        long nowMs = Util.getMillis();

        g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, 0.0F, 0.0F, this.imageWidth, this.imageHeight, TEX_W, TEX_H);

        drawEnergyBar(g, x + ENERGY_X, y + ENERGY_Y, nowMs);
        drawFluidTank(g, x + TANK_X, y + TANK_Y, nowMs);
        drawFlame(g, x + FLAME_X, y + FLAME_Y, nowMs);
        drawProgressArrow(g, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, g.mouseX(), g.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(g, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_CYAN);
        }

        // Live percentage status badge in the recessed dark-cyan window (x=118..166, y=52..68)
        int pct = Math.round(SynthesisMath.computeRatio(menu.getProgress(), menu.getMaxProgress()) * 100.0F);
        Component badge = pct > 0
                ? Component.literal(pct + "% BIO")
                : Component.translatableWithFallback("gui.latexcraft.bio_synthesizer.ready", "READY");
        LatexUiKit.drawCenteredTitle(g, this.font, badge, x + 118, y + 56, 48, 2, pct > 0 ? COL_STATUS : 0xFF5C7785);
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, ENERGY_V + (ENERGY_H - filled),
                    ENERGY_W, filled, TEX_W, TEX_H);
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 1100L) * Math.PI * 2.0) / 1100.0);
            int alpha = (int) (32.0 + 64.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x007AF8FF);
            g.fill(x, top, x + ENERGY_W, top + 1, 0xF0C8FFFF);
        }
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, 0x77102A33);
        }
    }

    private void drawFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int ripple = (int) ((nowMs / 200L) % TANK_RIPPLE_PERIOD);
            int destY = top;
            int rem = filled;
            int srcOff = ripple;
            while (rem > 0) {
                int chunk = Math.min(rem, TANK_REPEAT_H - srcOff);
                g.blit(GuiPipeline.TEXTURED, TEXTURE, x, destY, TANK_U, TANK_V + srcOff,
                        TANK_W, chunk, TEX_W, TEX_H);
                destY += chunk;
                rem -= chunk;
                srcOff = 0;
            }
            // Bioluminescent cyan-white shimmering meniscus
            g.fill(x, top, x + TANK_W, top + 1, 0xEEB8FFFF);
            int shift = (int) ((nowMs / 260L) % 6L);
            int glintX = x + 1 + (shift <= 3 ? shift : 6 - shift) * 2;
            g.fill(glintX, top, glintX + 4, top + 1, 0xFFFFFFFF);
        }
        for (int q = 1; q <= 3; q++) {
            int ty = y + (TANK_H * q) / 4;
            int tw = (q == 2) ? 8 : 5;
            g.fill(x, ty, x + tw, ty + 1, 0x991C3B47);
        }
    }

    private void drawFlame(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int off = FLAME_H - burnPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + off, FLAME_U, FLAME_V + off,
                    FLAME_W, burnPx, TEX_W, TEX_H);
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 460L) * Math.PI * 2.0) / 460.0);
                int alpha = (int) (40.0 + 75.0 * flicker);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (alpha << 24) | 0x00A6FFFF);
            }
        }
    }

    private void drawProgressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_W, TEX_H);
            int shaft = Math.min(progPx, ARROW_W - 6);
            if (shaft >= 4) {
                int pulseX = (int) ((nowMs / 70L) % shaft);
                g.fill(x + pulseX, y + 4, x + Math.min(shaft, pulseX + 4), y + 6, 0xD8D4FFFF);
            }
        }
    }

    private boolean isRunningOnFe() {
        return menu.getProgress() > 0 && menu.getBurnTime() <= 0 && menu.getEnergy() > 0;
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, this.titleLabelY, this.imageWidth, 12, COL_TITLE);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_LABEL, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mx = graphics.mouseX();
        int my = graphics.mouseY();

        if (isHovering(TANK_X, TANK_Y, TANK_W, TANK_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.bio_synthesizer.tank").withStyle(ChatFormatting.AQUA),
                            Component.literal(menu.getFluidAmountMb() + " / " + menu.getFluidCapacityMb() + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.bio_synthesizer.energy").withStyle(ChatFormatting.AQUA),
                            Component.literal(menu.getEnergy() + " / " + menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mx, my)) {
            int progress = menu.getProgress();
            int max = menu.getMaxProgress();
            int pct = Math.round(SynthesisMath.computeRatio(progress, max) * 100.0F);
            int rem = Math.max(0, max - progress);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.bio_synthesizer.progress", pct)
                                    .withStyle(ChatFormatting.AQUA),
                            Component.translatable("gui.latexcraft.bio_synthesizer.remaining",
                                    SynthesisMath.formatTicksAsSeconds(rem)).withStyle(ChatFormatting.GRAY),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mx, my
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mx, my)) {
            int burn = menu.getBurnTime();
            Component line2 = burn > 0
                    ? Component.translatable("gui.latexcraft.bio_synthesizer.burn_time",
                            SynthesisMath.formatTicksAsSeconds(burn)).withStyle(ChatFormatting.AQUA)
                    : (isRunningOnFe()
                            ? Component.translatable("gui.latexcraft.bio_synthesizer.fe_powered")
                                    .withStyle(ChatFormatting.AQUA)
                            : Component.translatable("gui.latexcraft.bio_synthesizer.bio_fuel_hint")
                                    .withStyle(ChatFormatting.DARK_GRAY));
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.bio_synthesizer.fuel").withStyle(ChatFormatting.WHITE),
                            line2
                    ),
                    mx, my
            );
        }
    }
}
