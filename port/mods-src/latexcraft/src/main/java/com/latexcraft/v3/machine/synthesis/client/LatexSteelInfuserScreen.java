package com.latexcraft.v3.machine.synthesis.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.synthesis.InfusionChamberLogic;
import com.latexcraft.v3.machine.synthesis.LatexSteelInfuserMenu;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
import com.latexcraft.v3.machine.synthesis.SynthesisMath;
import java.util.List;
import java.util.Locale;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Pressurized obsidian-steel &amp; violet-crimson GUI screen for the
 * <strong>Latex-Steel Infusion Chamber</strong> ({@code textures/gui/infusion_chamber_gui.png}).
 */
public class LatexSteelInfuserScreen extends AbstractContainerScreen<LatexSteelInfuserMenu> {
    public static final Identifier TEXTURE = SynthesisIdsV3.id("textures/gui/infusion_chamber_gui.png");

    private static final int TEX_W = 256;
    private static final int TEX_H = 256;

    public static final int ENERGY_X = 6;
    public static final int ENERGY_Y = 18;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 16;
    public static final int TANK_Y = 18;
    public static final int TANK_W = 14;
    public static final int TANK_H = 52;

    public static final int PRESSURE_X = 34;
    public static final int PRESSURE_Y = 18;
    public static final int PRESSURE_W = 8;
    public static final int PRESSURE_H = 52;

    public static final int FLAME_X = 70;
    public static final int FLAME_Y = 38;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 108;
    public static final int ARROW_Y = 24;
    public static final int ARROW_W = 24;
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
    private static final int PRESSURE_U = 206;
    private static final int PRESSURE_V = 30;

    private static final int COL_TITLE = 0xFFE8B8FF;
    private static final int COL_LABEL = 0xFFA8A3B8;

    public LatexSteelInfuserScreen(LatexSteelInfuserMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 36;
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
        drawPressureGauge(g, x + PRESSURE_X, y + PRESSURE_Y, nowMs);
        drawFlame(g, x + FLAME_X, y + FLAME_Y, nowMs);
        drawInfusionArrow(g, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, g.mouseX(), g.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(g, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_VIOLET);
        }
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, ENERGY_V + (ENERGY_H - filled),
                    ENERGY_W, filled, TEX_W, TEX_H);
            double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 1000L) * Math.PI * 2.0) / 1000.0);
            int alpha = (int) (28.0 + 60.0 * pulse);
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x00A6F4FF);
        }
    }

    private void drawFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledFluid(TANK_H);
        if (filled > 0) {
            int top = y + TANK_H - filled;
            int ripple = (int) ((nowMs / 210L) % TANK_RIPPLE_PERIOD);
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
            g.fill(x, top, x + TANK_W, top + 1, 0xEEFFF5FA);
        }
        for (int q = 1; q <= 3; q++) {
            int ty = y + (TANK_H * q) / 4;
            g.fill(x, ty, x + (q == 2 ? 7 : 4), ty + 1, 0x9938243E);
        }
    }

    private void drawPressureGauge(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = menu.getScaledPressure(PRESSURE_H);
        if (filled > 0) {
            int top = y + PRESSURE_H - filled;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, PRESSURE_U, PRESSURE_V + (PRESSURE_H - filled),
                    PRESSURE_W, filled, TEX_W, TEX_H);
            if (menu.getPressureKpa() >= InfusionChamberLogic.HIGH_PRESSURE_THRESHOLD_KPA) {
                double pulse = 0.5 + 0.5 * Math.sin(((nowMs % 640L) * Math.PI * 2.0) / 640.0);
                int alpha = (int) (45.0 + 95.0 * pulse);
                g.fill(x, top, x + PRESSURE_W, top + 2, (alpha << 24) | 0x00FF72B8);
            }
        }
        // Threshold mark at 500 kPa
        int midY = y + PRESSURE_H / 2;
        g.fill(x, midY, x + PRESSURE_W, midY + 1, 0xAAFFE28A);
    }

    private void drawFlame(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int off = FLAME_H - burnPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + off, FLAME_U, FLAME_V + off,
                    FLAME_W, burnPx, TEX_W, TEX_H);
            if (burnPx >= 5) {
                double flicker = 0.5 + 0.5 * Math.sin(((nowMs % 420L) * Math.PI * 2.0) / 420.0);
                int alpha = (int) (36.0 + 70.0 * flicker);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (alpha << 24) | 0x00FFD6FF);
            }
        }
    }

    private void drawInfusionArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_W, TEX_H);
            int shaft = Math.min(progPx, ARROW_W - 6);
            if (shaft >= 4) {
                int pulseX = (int) ((nowMs / 65L) % shaft);
                g.fill(x + pulseX, y + 4, x + Math.min(shaft, pulseX + 4), y + 6, 0xE0FFC4F2);
            }
        }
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
                            Component.translatable("gui.latexcraft.infusion_chamber.tank")
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.literal(menu.getFluidAmountMb() + " / " + menu.getFluidCapacityMb() + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mx, my)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.infusion_chamber.energy")
                                    .withStyle(ChatFormatting.AQUA),
                            Component.literal(menu.getEnergy() + " / " + menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mx, my
            );
        } else if (isHovering(PRESSURE_X, PRESSURE_Y, PRESSURE_W, PRESSURE_H, mx, my)) {
            int kpa = menu.getPressureKpa();
            float mult = InfusionChamberLogic.computePressureSpeedMultiplier(kpa);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.infusion_chamber.pressure")
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.literal(kpa + " / " + menu.getMaxPressureKpa() + " kPa")
                                    .withStyle(kpa >= InfusionChamberLogic.HIGH_PRESSURE_THRESHOLD_KPA
                                            ? ChatFormatting.GOLD : ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.infusion_chamber.speed_mult",
                                    String.format(Locale.ROOT, "%.2fx", mult)).withStyle(ChatFormatting.DARK_AQUA)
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
                            Component.translatable("gui.latexcraft.infusion_chamber.progress", pct)
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.translatable("gui.latexcraft.infusion_chamber.remaining",
                                    SynthesisMath.formatTicksAsSeconds(rem)).withStyle(ChatFormatting.GRAY),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mx, my
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mx, my)) {
            int burn = menu.getBurnTime();
            Component line2 = burn > 0
                    ? Component.translatable("gui.latexcraft.infusion_chamber.burn_time",
                            SynthesisMath.formatTicksAsSeconds(burn)).withStyle(ChatFormatting.GOLD)
                    : Component.translatable("gui.latexcraft.infusion_chamber.power_hint")
                            .withStyle(ChatFormatting.GRAY);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.infusion_chamber.fuel").withStyle(ChatFormatting.WHITE),
                            line2
                    ),
                    mx, my
            );
        }
    }
}
