package com.latexcraft.v3.machine.refinery.client;

import com.latexcraft.v3.client.ui.LatexUiKit;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveLogic;
import com.latexcraft.v3.machine.refinery.CuringAutoclaveMenu;
import com.latexcraft.v3.machine.refinery.RefineryIds;
import java.util.List;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.util.ARGB;
import net.minecraft.util.Util;
import net.minecraft.world.entity.player.Inventory;

/**
 * Custom volcanic-obsidian &amp; crimson-magenta studio GUI for the Pressurized Curing Autoclave
 * ({@code textures/gui/curing_autoclave_gui.png}).
 *
 * <p>Displays FE energy bar, dynamic thermal fluid tank (molten black latex, bioluminescent liquid
 * goo, or liquid latex), live vertical Barometer/Pressure Gauge with target-pressure threshold
 * needle, furnace flame, pressurized curing arrow, and crisp hover tooltips.
 */
public final class CuringAutoclaveScreen extends AbstractContainerScreen<CuringAutoclaveMenu> {
    public static final Identifier TEXTURE = RefineryIds.id("textures/gui/curing_autoclave_gui.png");

    private static final int TEX_W = 256;
    private static final int TEX_H = 256;

    // Destination rectangles aligned 1:1 with curing_autoclave_gui.png
    public static final int ENERGY_X = 7;
    public static final int ENERGY_Y = 17;
    public static final int ENERGY_W = 6;
    public static final int ENERGY_H = 52;

    public static final int TANK_X = 17;
    public static final int TANK_Y = 17;
    public static final int TANK_W = 16;
    public static final int TANK_H = 52;

    public static final int PRESSURE_X = 37;
    public static final int PRESSURE_Y = 17;
    public static final int PRESSURE_W = 8;
    public static final int PRESSURE_H = 52;

    public static final int FLAME_X = 67;
    public static final int FLAME_Y = 38;
    public static final int FLAME_W = 12;
    public static final int FLAME_H = 12;

    public static final int ARROW_X = 98;
    public static final int ARROW_Y = 37;
    public static final int ARROW_W = 28;
    public static final int ARROW_H = 12;

    // JEI click area covers the pressurized infusion arrow cleanly
    public static final int JEI_CLICK_X = 96;
    public static final int JEI_CLICK_Y = 34;
    public static final int JEI_CLICK_W = 32;
    public static final int JEI_CLICK_H = 18;

    // Sprite UV origins in the right atlas strip (x >= 176)
    private static final int FLAME_U = 176;
    private static final int FLAME_V = 0;
    private static final int ARROW_U = 176;
    private static final int ARROW_V = 14;
    private static final int TANK_SHEEN_U = 176;
    private static final int TANK_SHEEN_V = 30;
    private static final int ENERGY_U = 196;
    private static final int ENERGY_V = 30;
    private static final int PRESSURE_U = 206;
    private static final int PRESSURE_V = 30;

    private static final int COL_TITLE = 0xFFFCE8EE;
    private static final int COL_INV_LABEL = 0xFFB8AEBC;
    private static final int COL_TICK = 0x993E3446;
    private static final int COL_TICK_HI = 0x33FFFFFF;

    public CuringAutoclaveScreen(CuringAutoclaveMenu menu, Inventory playerInventory, Component title) {
        super(menu, playerInventory, title, 176, 166);
        this.titleLabelX = 8;
        this.titleLabelY = 5;
        this.inventoryLabelX = 8;
        this.inventoryLabelY = 74;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor graphics) {
        super.extractBackground(graphics);
        int x = this.leftPos;
        int y = this.topPos;
        long nowMs = Util.getMillis();

        // Main 176x166 heavy pressurized vessel GUI chassis
        graphics.blit(
                GuiPipeline.TEXTURED,
                TEXTURE,
                x, y,
                0.0F, 0.0F,
                this.imageWidth, this.imageHeight,
                TEX_W, TEX_H
        );

        drawEnergyBar(graphics, x + ENERGY_X, y + ENERGY_Y, nowMs);
        drawThermalFluidTank(graphics, x + TANK_X, y + TANK_Y, nowMs);
        drawPressureGauge(graphics, x + PRESSURE_X, y + PRESSURE_Y, nowMs);
        drawFlame(graphics, x + FLAME_X, y + FLAME_Y, nowMs);
        drawProgressArrow(graphics, x + ARROW_X, y + ARROW_Y, nowMs);
        if (isHovering(JEI_CLICK_X, JEI_CLICK_Y, JEI_CLICK_W, JEI_CLICK_H, graphics.mouseX(), graphics.mouseY())) {
            LatexUiKit.drawJeiHoverHighlight(graphics, x + ARROW_X, y + ARROW_Y, ARROW_W, ARROW_H, LatexUiKit.COL_ACCENT_MAGENTA);
        }
    }

    private void drawEnergyBar(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledEnergy(ENERGY_H);
        if (filled > 0) {
            int top = y + ENERGY_H - filled;
            int srcV = ENERGY_V + (ENERGY_H - filled);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, ENERGY_U, srcV, ENERGY_W, filled, TEX_W, TEX_H);

            boolean active = this.menu.getPressureKpa() > 0 && this.menu.getBurnTime() <= 0;
            double phase = ((nowMs % (active ? 850L : 1800L)) * (Math.PI * 2.0)) / (active ? 850.0 : 1800.0);
            int alpha = (int) ((active ? 42.0 : 16.0) + (active ? 64.0 : 24.0) * (0.5 + 0.5 * Math.sin(phase)));
            g.fill(x + 1, top, x + 3, y + ENERGY_H, (alpha << 24) | 0x00A8FAFF);
            g.fill(x, top, x + ENERGY_W, top + 1, 0xE8D8FDFF);
        }
        for (int dy = 8; dy < ENERGY_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, 0x6612242E);
        }
    }

    private void drawThermalFluidTank(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filledPx = this.menu.getScaledFluid(TANK_H);
        int fluidKind = this.menu.getFluidKind();
        if (filledPx > 0 && fluidKind != RefineryIds.FLUID_KIND_EMPTY) {
            int top = y + TANK_H - filledPx;
            int baseColor = RefineryIds.fluidKindArgb(fluidKind);
            int r = ARGB.red(baseColor);
            int gr = ARGB.green(baseColor);
            int b = ARGB.blue(baseColor);

            int darkCol = ARGB.color(255, Math.max(0, r - 30), Math.max(0, gr - 26), Math.max(0, b - 24));
            int hiCol = ARGB.color(255, Math.min(255, r + 38), Math.min(255, gr + 30), Math.min(255, b + 34));
            g.fill(x, top, x + TANK_W, y + TANK_H, baseColor);
            g.fill(x, top, x + 2, y + TANK_H, darkCol);
            g.fill(x + TANK_W - 2, top, x + TANK_W, y + TANK_H, darkCol);
            g.fill(x + 3, top, x + 6, y + TANK_H, hiCol);

            // Molten black latex shows glowing crimson magma veins pulsing upward
            int ripple = (int) ((nowMs / 170L) % 8L);
            int bandCol = (fluidKind == RefineryIds.FLUID_KIND_MOLTEN_LATEX)
                    ? 0x88FF6B8A
                    : ARGB.color(56, Math.min(255, r + 60), Math.min(255, gr + 60), Math.min(255, b + 60));
            for (int row = y + TANK_H - 1 - ripple; row >= top; row -= 8) {
                g.fill(x + 1, row, x + TANK_W - 1, row + 1, bandCol);
            }

            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, TANK_SHEEN_U, TANK_SHEEN_V + (TANK_H - filledPx),
                    TANK_W, filledPx, TEX_W, TEX_H);

            int meniscus = ARGB.color(240, Math.min(255, r + 90), Math.min(255, gr + 85), Math.min(255, b + 85));
            g.fill(x, top, x + TANK_W, top + 1, meniscus);
        }

        for (int q = 1; q <= 3; q++) {
            int ty = y + (TANK_H * q) / 4;
            int tw = (q == 2) ? 8 : 5;
            g.fill(x, ty, x + tw, ty + 1, COL_TICK);
            if (ty + 1 < y + TANK_H) {
                g.fill(x, ty + 1, x + tw - 1, ty + 2, COL_TICK_HI);
            }
        }
    }

    private void drawPressureGauge(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int filled = this.menu.getScaledPressure(PRESSURE_H);
        if (filled > 0) {
            int top = y + PRESSURE_H - filled;
            int srcV = PRESSURE_V + (PRESSURE_H - filled);
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, top, PRESSURE_U, srcV, PRESSURE_W, filled, TEX_W, TEX_H);

            boolean reached = this.menu.getTargetPressureKpa() > 0
                    && this.menu.getPressureKpa() >= this.menu.getTargetPressureKpa();
            if (reached) {
                double p = 0.5 + 0.5 * Math.sin(((nowMs % 640L) * Math.PI * 2.0) / 640.0);
                int alpha = (int) (45.0 + 85.0 * p);
                g.fill(x + 1, top, x + PRESSURE_W - 1, top + 2, (alpha << 24) | 0x00FFD8EA);
            }
        }

        // Barometer graduation ticks
        for (int dy = 10; dy < PRESSURE_H; dy += 10) {
            g.fill(x, y + dy, x + 3, y + dy + 1, 0x881A1624);
        }

        // Target pressure needle marker (gold/white line across the column)
        int targetPx = this.menu.getScaledTargetPressure(PRESSURE_H);
        if (targetPx > 0) {
            int markerY = Math.max(y, Math.min(y + PRESSURE_H - 1, y + PRESSURE_H - targetPx));
            g.fill(x - 1, markerY, x + PRESSURE_W + 1, markerY + 1, 0xFFFFE066);
        }
    }

    private void drawFlame(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int burnPx = this.menu.getScaledBurn(FLAME_H);
        if (burnPx > 0) {
            int off = FLAME_H - burnPx;
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y + off, FLAME_U, FLAME_V + off, FLAME_W, burnPx, TEX_W, TEX_H);
            if (burnPx >= 5) {
                double f = 0.5 + 0.5 * Math.sin(((nowMs % 380L) * Math.PI * 2.0) / 380.0);
                int a = (int) (40.0 + 68.0 * f);
                g.fill(x + 5, y + FLAME_H - 3, x + 7, y + FLAME_H - 1, (a << 24) | 0x00FFF2C8);
            }
        }
    }

    private void drawProgressArrow(GuiGraphicsExtractor g, int x, int y, long nowMs) {
        int progPx = this.menu.getScaledProgress(ARROW_W);
        if (progPx > 0) {
            g.blit(GuiPipeline.TEXTURED, TEXTURE, x, y, ARROW_U, ARROW_V, progPx, ARROW_H, TEX_W, TEX_H);
            int shaft = Math.min(progPx, ARROW_W - 6);
            if (shaft >= 4) {
                int pulse = (int) ((nowMs / 75L) % shaft);
                g.fill(x + pulse, y + 4, x + Math.min(shaft, pulse + 3), y + 5, 0xCCFFD4E8);
            }
        }
    }

    @Override
    protected void extractLabels(GuiGraphicsExtractor graphics) {
        LatexUiKit.drawCenteredTitle(
                graphics, this.font, this.title, 0, this.titleLabelY, this.imageWidth, 12, COL_TITLE);
        graphics.text(this.font, this.playerInventoryTitle, this.inventoryLabelX, this.inventoryLabelY, COL_INV_LABEL, false);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        if (!this.menu.getCarried().isEmpty()) {
            return;
        }
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();

        if (isHovering(TANK_X, TANK_Y, TANK_W, TANK_H, mouseX, mouseY)) {
            int kind = this.menu.getFluidKind();
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.curing_autoclave.tank")
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.translatable(RefineryIds.fluidKindTranslationKey(kind))
                                    .withStyle(kind == RefineryIds.FLUID_KIND_MOLTEN_LATEX
                                            ? ChatFormatting.RED : ChatFormatting.WHITE),
                            Component.literal(this.menu.getFluidMb() + " / "
                                    + CuringAutoclaveLogic.TANK_CAPACITY_MB + " mB")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(PRESSURE_X, PRESSURE_Y, PRESSURE_W, PRESSURE_H, mouseX, mouseY)) {
            int cur = this.menu.getPressureKpa();
            int target = this.menu.getTargetPressureKpa();
            ChatFormatting col = (target > 0 && cur >= target) ? ChatFormatting.LIGHT_PURPLE : ChatFormatting.GOLD;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.curing_autoclave.pressure",
                                    CuringAutoclaveLogic.formatPressureBar(cur), cur)
                                    .withStyle(col),
                            target > 0
                                    ? Component.translatable("gui.latexcraft.curing_autoclave.pressure_target",
                                            CuringAutoclaveLogic.formatPressureBar(target)).withStyle(ChatFormatting.YELLOW)
                                    : Component.translatable("gui.latexcraft.curing_autoclave.pressure_idle")
                                            .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(ENERGY_X, ENERGY_Y, ENERGY_W, ENERGY_H, mouseX, mouseY)) {
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.refinery.energy").withStyle(ChatFormatting.AQUA),
                            Component.literal(this.menu.getEnergy() + " / " + this.menu.getEnergyCapacity() + " FE")
                                    .withStyle(ChatFormatting.GRAY)
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(ARROW_X, ARROW_Y, ARROW_W, ARROW_H, mouseX, mouseY)) {
            int prog = this.menu.getProgress();
            int max = this.menu.getMaxProgress();
            int pct = Math.round(CuringAutoclaveLogic.computeRatio(prog, max) * 100.0F);
            int rem = Math.max(0, max - prog);
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.curing_autoclave.progress", pct)
                                    .withStyle(ChatFormatting.LIGHT_PURPLE),
                            Component.translatable("gui.latexcraft.refinery.remaining",
                                    PolymerCentrifugeScreen.formatTicksAsSeconds(rem)).withStyle(ChatFormatting.GRAY),
                            LatexUiKit.buildJeiClickHint()
                    ),
                    mouseX, mouseY
            );
        } else if (isHovering(FLAME_X, FLAME_Y, FLAME_W, FLAME_H, mouseX, mouseY)) {
            int burn = this.menu.getBurnTime();
            int pct = burn > 0 ? Math.round(CuringAutoclaveLogic.computeRatio(burn, this.menu.getBurnDuration()) * 100.0F) : 0;
            graphics.setComponentTooltipForNextFrame(
                    this.font,
                    List.of(
                            Component.translatable("gui.latexcraft.refinery.fuel", pct)
                                    .withStyle(burn > 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY),
                            Component.translatable("gui.latexcraft.refinery.burn_time",
                                    PolymerCentrifugeScreen.formatTicksAsSeconds(burn))
                                    .withStyle(burn > 0 ? ChatFormatting.YELLOW : ChatFormatting.DARK_GRAY)
                    ),
                    mouseX, mouseY
            );
        }
    }
}
